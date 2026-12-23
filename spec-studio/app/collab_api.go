package main

import (
	"context"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"html"
	"io/fs"
	"net/http"
	"os"
	"path"
	"strings"
	"sync"
	"time"
)

//go:embed collab.js
var collabJS string

//go:embed collab.css
var collabCSS string

//go:embed collab_launch.js
var collabLaunch string

var collabMu sync.Mutex

func collaborationOrigin() string {
	return strings.Replace(origin, "127.0.0.1:", "localhost:", 1)
}

func workspaceURL() string { return collaborationOrigin() + "/__app/workspace" }

// Project HTML and proposals are content, so the credential form lives on
// a separate browser origin that never serves project files.
func handleCollaborationPortal(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("X-Frame-Options", "DENY")
	w.Header().Set("Referrer-Policy", "no-referrer")
	switch r.URL.Path {
	case "/__app/workspace", "/__app/collab-page":
		if r.Method != http.MethodGet {
			break
		}
		mu.Lock()
		lastSeen = time.Now()
		portalSeen = lastSeen
		mu.Unlock()
		nonce := collabID()
		workspace := r.URL.Path == "/__app/workspace"
		var frame string
		if workspace {
			frame = fmt.Sprintf(`<iframe class="ssk-workspace-document" title="設計文件" src="%s/index.html?ssk-workspace=1" sandbox="allow-same-origin allow-scripts allow-forms allow-modals allow-downloads allow-popups allow-popups-to-escape-sandbox" allow="clipboard-write"></iframe>`, html.EscapeString(origin))
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'self' 'nonce-"+nonce+"'; style-src 'self'; img-src data:; connect-src 'self'; frame-src "+origin+"; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
		fmt.Fprintf(w, `<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title><link rel="stylesheet" href="/__app/collab.css"><script nonce="%s">window.SSK_COLLAB={token:%q,projectURL:%q,openOnLoad:%t};</script><script src="/__app/collab.js" defer></script></head><body>%s</body></html>`, html.EscapeString(projectWindowTitle(root)), nonce, collabToken, origin+"/", !workspace || needsCollabPackage(), frame)
		return
	case "/__app/collab.js", "/__app/collab.css":
		if r.Method != http.MethodGet {
			break
		}
		content, kind := collabJS, "text/javascript; charset=utf-8"
		if strings.HasSuffix(r.URL.Path, ".css") {
			content, kind = collabCSS, "text/css; charset=utf-8"
		}
		w.Header().Set("Content-Type", kind)
		fmt.Fprint(w, content)
		return
	case "/__app/collaboration":
		handleCollaboration(w, r)
		return
	case "/__app/collab-progress":
		if r.Method != http.MethodPost || !collabAuthorized(r) {
			break
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		json.NewEncoder(w).Encode(currentCollabTransfer.Load())
		return
	case "/__app/collab-ping":
		if r.Method != http.MethodPost || !collabAuthorized(r) {
			break
		}
		mu.Lock()
		lastSeen = time.Now()
		portalSeen = lastSeen
		mu.Unlock()
		w.WriteHeader(http.StatusNoContent)
		return
	case "/__app/collab-bye":
		if r.Method != http.MethodPost || !collabAuthorized(r) {
			break
		}
		mu.Lock()
		byeAt = time.Now()
		portalSeen = time.Time{}
		mu.Unlock()
		w.WriteHeader(http.StatusNoContent)
		return
	}
	http.NotFound(w, r)
}

func collabAuthorized(r *http.Request) bool {
	return collabToken != "" && r.Header.Get("X-SSK-Token") == collabToken &&
		r.Header.Get("Origin") == collaborationOrigin()
}

type collabRequest struct {
	Action     string         `json:"action"`
	Repo       string         `json:"repo"`
	Credential string         `json:"credential"`
	Invite     string         `json:"invite"`
	Author     string         `json:"author"`
	Note       string         `json:"note"`
	Stamp      string         `json:"stamp"`
	Refs       bool           `json:"refs"`
	ID         string         `json:"id"`
	Path       string         `json:"path"`
	Kind       string         `json:"kind"`
	Receive    bool           `json:"receive"` // 只取得更新，不送出本機內容
	Merges     []mergeChoice  `json:"merges"`
	Decisions  []itemDecision `json:"decisions"`
}

func collabAccount(kind, name string) string { return kind + "-" + collabHash([]byte(name))[:32] }

func validCollabToken(credential string) bool {
	return credential != "" && len(credential) <= 1024 && !strings.ContainsAny(credential, " \r\n\t")
}

func (s *collabSession) testConnection(ctx context.Context, q collabRequest) error {
	repo, project := s.state.Repo, s.state.Project
	credential := strings.TrimSpace(q.Credential)
	var err error
	if q.Repo != "" || repo == "" {
		repo, err = parseCollabRepo(q.Repo)
		if err != nil {
			return err
		}
		project = collabID()
	} else if credential == "" {
		credential, err = loadCollabCredential(collabAccount("github", repo))
		if err != nil {
			return err
		}
	}
	if !validCollabToken(credential) {
		return errors.New("請貼上有效的 GitHub token")
	}
	github, err := newCollabGitHub(ctx, repo, credential)
	if err != nil {
		return err
	}
	return github.probe(ctx, project)
}

func (s *collabSession) connect(ctx context.Context, credential string) error {
	var err error
	if s.invite.Project == "" {
		code, err := loadCollabCredential(collabAccount("project", s.state.Project))
		if err != nil {
			return err
		}
		s.invite, err = decodeCollabInvite(code)
		if err != nil {
			return err
		}
		if s.invite.Project != s.state.Project || s.invite.Repo != s.state.Repo {
			return errors.New("本機專案與憑證庫的加入碼不一致")
		}
	}
	if credential == "" {
		credential, err = loadCollabCredential(collabAccount("github", s.invite.Repo))
		if err != nil {
			return err
		}
	}
	s.remote, err = newCollabGitHub(ctx, s.invite.Repo, credential)
	return err
}

func (s *collabSession) setup(ctx context.Context, request collabRequest) (any, error) {
	author := strings.TrimSpace(request.Author)
	credential := strings.TrimSpace(request.Credential)
	if author == "" || len([]rune(author)) > 80 {
		return nil, errors.New("請填寫 80 字以內的協作顯示名稱")
	}
	if !validCollabToken(credential) {
		return nil, errors.New("請貼上有效的 GitHub token")
	}
	var err error
	var creatorDevice string
	if request.Action == "create" {
		if s.state.Project != "" {
			return nil, errors.New("這個工作區已連結協作專案")
		}
		repo, err := parseCollabRepo(request.Repo)
		if err != nil {
			return nil, err
		}
		if !isProject(root) {
			return nil, errors.New("請先用現有 spec-studio 專案發起協作")
		}
		creatorDevice, err = collabDevice()
		if err != nil {
			return nil, err
		}
		s.invite = collabInvite{collabFormat, repo, collabID(), randomBytes(32)}
	} else {
		if !isProject(s.root.Name()) {
			return nil, errors.New("空白工作區請使用含 App、工具及 Skill 的協作加入包")
		}
		s.invite, err = decodeCollabInvite(request.Invite)
		if err != nil {
			return nil, err
		}
		if s.state.Project != "" && (s.state.Project != s.invite.Project || s.state.Repo != s.invite.Repo) {
			return nil, errors.New("這個資料夾已連結其他專案，請從另一個專案資料夾開啟 App")
		}
	}
	if err := s.connect(ctx, credential); err != nil {
		return nil, err
	}
	head, err := s.remote.head(ctx)
	if err != nil {
		return nil, err
	}
	if request.Action == "join" {
		if _, err := s.current(ctx, head); err != nil {
			return nil, err
		}
	}
	if err := storeCollabCredential(collabAccount("github", s.invite.Repo), credential); err != nil {
		return nil, err
	}
	if err := storeCollabCredential(collabAccount("project", s.invite.Project), s.invite.encode()); err != nil {
		return nil, err
	}
	s.state.Project, s.state.Repo, s.state.Author = s.invite.Project, s.invite.Repo, author
	if request.Action == "create" {
		s.state.CreatorDevice = creatorDevice
		s.state.Refs = request.Refs
		s.state.NewProject = true
	}
	return nil, s.save()
}

func (s *collabSession) action(ctx context.Context, q collabRequest) (any, error) {
	if len([]rune(q.Note)) > 4000 || len(q.Merges) > 10000 || len(q.Decisions) > 10000 {
		return nil, errors.New("說明或選取範圍太長")
	}
	if q.Action != "reset" && q.Action != "status" && q.Action != "sync-log" && q.Action != "proposal-activity-details" {
		if _, err := s.root.Lstat(collabResetFile); !errors.Is(err, fs.ErrNotExist) {
			if err != nil {
				return nil, err
			}
			return nil, errors.New("請從設定接續上次未完成的專案協作重設")
		}
	}

	switch q.Action {
	case "status":
		var project struct{ Name string }
		_ = readCollabJSON(s.root, "project.json", &project)
		packageName := ""
		if s.state.Project == "" && pendingCollabPackage(s.root) {
			bundle, bundleErr := readCollabPackage(s.root)
			if bundleErr != nil {
				return nil, bundleErr
			}
			packageName = bundle.Name
		}
		return map[string]any{"project": s.state.Project, "repo": s.state.Repo, "author": s.state.Author,
			"version": s.state.Version, "hasLocal": isProject(root), "openRound": openRound(s.root),
			"newProject": s.state.NewProject, "canResetRemote": s.isCreatorDevice(), "joinPackage": packageName, "name": project.Name}, nil
	case "create", "join":
		return s.setup(ctx, q)
	case "join-package":
		designMu.Lock()
		defer designMu.Unlock()
		return s.joinPackage(ctx, q.Author)
	case "test-connection":
		return nil, s.testConnection(ctx, q)
	}
	if s.state.Project == "" {
		return nil, errors.New("請先發起或加入協作")
	}
	switch q.Action {
	case "reset":
		designMu.Lock()
		defer designMu.Unlock()
		return s.resetCollaboration(ctx, q.ID, q.Note)
	case "export-package":
		if s.state.Version == "" {
			return nil, errors.New("請先同步第一版")
		}
		designMu.Lock()
		defer designMu.Unlock()
		if err := s.connect(ctx, ""); err != nil {
			return nil, err
		}
		if result := s.sync(ctx, nil, nil, true); result.Stopped != "" {
			return nil, errors.New("匯出前的同步尚未完成。" + result.Stopped)
		}
		file, err := s.exportPackage(ctx)
		return map[string]string{"path": file}, err
	case "invite":
		if s.state.Version == "" {
			return nil, errors.New("請先同步第一版")
		}
		code, err := loadCollabCredential(collabAccount("project", s.state.Project))
		return map[string]string{"invite": code}, err
	case "new-token":
		credential := strings.TrimSpace(q.Credential)
		if !validCollabToken(credential) {
			return nil, errors.New("請貼上有效的 GitHub token")
		}
		if err := s.connect(ctx, credential); err != nil {
			return nil, err
		}
		head, err := s.remote.head(ctx)
		if err != nil {
			return nil, err
		}
		if s.state.Version != "" {
			if _, err := s.current(ctx, head); err != nil {
				return nil, err
			}
		}
		return nil, storeCollabCredential(collabAccount("github", s.state.Repo), credential)
	case "sync-log":
		return s.syncLog()
	case "proposal-activity-details":
		return s.proposalActivityDetails(q.ID)
	}
	if err := s.connect(ctx, ""); err != nil {
		return nil, err
	}
	switch q.Action {
	case "sync":
		designMu.Lock()
		defer designMu.Unlock()
		return s.sync(ctx, q.Merges, q.Decisions, !q.Receive), nil
	case "first-version":
		if s.state.Version != "" {
			return nil, errors.New("這個專案已經有線上版本")
		}
		return s.publish(ctx, "", "")
	case "preview-item-image":
		designMu.Lock()
		defer designMu.Unlock()
		return s.previewItemImage(ctx, q.ID, q.Stamp, q.Kind)
	case "preview-file":
		return s.previewFile(ctx, q.Path, q.Kind)
	case "remote-copy":
		return s.copyRemoteForReview(ctx, q.Path)
	case "rotate-key":
		return s.rotateKey(ctx)
	default:
		return nil, errors.New("無法辨識協作操作")
	}
}

func (s *collabSession) remoteFile(ctx context.Context, name string) (string, []byte, error) {
	if !shareCollabFile(name, true) {
		return "", nil, errors.New("無法讀取這個路徑")
	}
	head, err := s.remote.head(ctx)
	if err != nil {
		return "", nil, err
	}
	version, err := s.current(ctx, head)
	if err != nil {
		return "", nil, err
	}
	file, ok := version.Files[name]
	if !ok {
		return "", nil, errors.New("線上已沒有這個檔案")
	}
	data, err := s.file(ctx, head, file)
	return version.ID, data, err
}

// previewFile 讓使用者並排看兩邊的圖檔，再決定留哪一張。
func (s *collabSession) previewFile(ctx context.Context, name, side string) (any, error) {
	mime := map[string]string{".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
		".webp": "image/webp", ".gif": "image/gif"}[strings.ToLower(path.Ext(name))]
	if mime == "" || !shareCollabFile(name, true) {
		return nil, errors.New("這個檔案沒有預覽圖")
	}
	var data []byte
	var err error
	if side == "local" {
		data, err = collabLocalBytes(s.root, name)
	} else {
		_, data, err = s.remoteFile(ctx, name)
	}
	return map[string]any{"mime": mime, "data": data}, err
}

func (s *collabSession) copyRemoteForReview(ctx context.Context, name string) (any, error) {
	version, data, err := s.remoteFile(ctx, name)
	if err != nil {
		return nil, err
	}
	local := collabLocal + "/review/" + version + "/" + name
	if err := collabWrite(s.root, local, data, 0o600); err != nil {
		return nil, err
	}
	return map[string]string{"path": path.Join(root, local)}, nil
}

func handleCollaboration(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost || !collabAuthorized(r) || !strings.HasPrefix(r.Header.Get("Content-Type"), "application/json") {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	collabMu.Lock()
	defer collabMu.Unlock()
	var q collabRequest
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(&q); err != nil {
		writeCollabResponse(w, nil, errors.New("無法讀取協作操作"))
		return
	}
	local, err := os.OpenRoot(root)
	if err != nil {
		writeCollabResponse(w, nil, err)
		return
	}
	defer local.Close()
	if _, err := local.Lstat(collabLocal); err == nil {
		info, err := local.Lstat(collabLocal)
		if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
			writeCollabResponse(w, nil, errors.New("本機協作資料夾無效"))
			return
		}
	} else if !errors.Is(err, fs.ErrNotExist) {
		writeCollabResponse(w, nil, err)
		return
	}
	if err := recoverCollabTransaction(local); err != nil {
		writeCollabResponse(w, nil, err)
		return
	}
	state, err := readCollabState(local)
	if err != nil {
		writeCollabResponse(w, nil, fmt.Errorf("無法讀取本機協作設定：%w", err))
		return
	}
	s := collabSession{root: local, state: state}
	ctx := r.Context()
	switch q.Action {
	case "reset", "sync", "join-package", "export-package":
		ctx = trackCollabTransfer(ctx)
		defer currentCollabTransfer.Store(nil)
	}
	result, err := s.action(ctx, q)
	switch {
	case err == nil && q.Action == "join-package":
		_ = s.cacheSharedActivity(ctx) // 紀錄未送出時，下次同步會再補上
	case err != nil && q.Action == "join-package":
		s.logFailure("download", err)
	case err != nil && q.Action == "export-package":
		s.logFailure("export", err)
	}
	writeCollabResponse(w, result, err)
}

func writeCollabResponse(w http.ResponseWriter, result any, err error) {
	if err != nil {
		w.WriteHeader(http.StatusBadRequest)
		json.NewEncoder(w).Encode(map[string]string{"error": err.Error()})
		return
	}
	json.NewEncoder(w).Encode(result)
}
