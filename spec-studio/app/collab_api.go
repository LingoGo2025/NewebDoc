package main

import (
	"bytes"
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
	Selected   []string       `json:"selected"`
	UseCloud   []string       `json:"useCloud"`
	KeepLocal  []string       `json:"keepLocal"`
	Refs       bool           `json:"refs"`
	ID         string         `json:"id"`
	Path       string         `json:"path"`
	Kind       string         `json:"kind"`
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
		s.invite = collabInvite{collabFormat, repo, collabID(), randomBytes(32)}
	} else {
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
		if _, err := s.root.Lstat(collabOutbox + "/proposal.json"); err == nil && s.state.Project != "" {
			code, err := loadCollabCredential(collabAccount("project", s.state.Project))
			if err != nil {
				return nil, err
			}
			old, err := decodeCollabInvite(code)
			if err != nil {
				return nil, err
			}
			if !bytes.Equal(old.Key, s.invite.Key) {
				migration := *s
				migration.invite = old
				if err := migration.migrateOutbox(s.invite); err != nil {
					return nil, err
				}
			}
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
		s.state.Refs = request.Refs
		s.state.NewProject = true
	}
	return nil, s.save()
}

func (s *collabSession) action(ctx context.Context, q collabRequest) (any, error) {
	if len([]rune(q.Note)) > 4000 || len(q.Selected) > 10000 || len(q.Decisions) > 10000 {
		return nil, errors.New("提案說明或選取範圍太長")
	}
	switch q.Action {
	case "status":
		proposals, err := s.downloadedProposals()
		var project struct{ Name string }
		_ = readCollabJSON(s.root, "project.json", &project)
		_, pending := s.root.Stat(collabOutbox + "/proposal.json")
		packageName := ""
		if s.state.Project == "" && pendingCollabPackage(s.root) {
			bundle, bundleErr := readCollabPackage(s.root)
			if bundleErr != nil {
				return nil, bundleErr
			}
			packageName = bundle.Name
		}
		return map[string]any{"project": s.state.Project, "repo": s.state.Repo, "author": s.state.Author,
			"version": s.state.Version, "prepared": s.state.Prepared, "pending": pending == nil,
			"proposals": proposals, "handled": s.state.Handled, "hasLocal": isProject(root),
			"newProject": s.state.NewProject, "joinPackage": packageName, "name": project.Name}, err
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
	case "export-package":
		if s.state.Version == "" {
			return nil, errors.New("請先發布或下載第一版")
		}
		designMu.Lock()
		defer designMu.Unlock()
		if err := s.connect(ctx, ""); err != nil {
			return nil, err
		}
		if err := s.syncForExport(ctx); err != nil {
			return nil, err
		}
		file, err := s.exportPackage(ctx)
		return map[string]string{"path": file}, err
	case "invite":
		if s.state.Version == "" {
			return nil, errors.New("請先發布或下載第一版")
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
	case "proposal-plan":
		return s.proposalPlan()
	case "sync-log":
		return s.syncLog()
	case "preview-proposal":
		value, err := s.previewProposal(q.ID, q.Path, q.Kind)
		return map[string]string{"text": value}, err
	case "round":
		guide, err := s.prepareRound(q.Selected)
		if err != nil {
			return nil, err
		}
		return map[string]string{"path": path.Join(root, guide), "prompt": "請讀取工作區的 " + guide + "，先核對這一輪的提案與影響範圍，再依現有 spec-studio 規範處理並逐條回填。完成後請留下摘要供我審閱。"}, nil
	case "round-guide":
		if !collabIDPattern.MatchString(s.state.Prepared) {
			return nil, errors.New("目前沒有待發布的 AI 輪次")
		}
		guide := collabRounds + "/" + s.state.Prepared + "/交辦說明.md"
		return map[string]string{"path": path.Join(root, guide), "prompt": "請接續工作區的 " + guide + "。沿用原輪次、比對原文與提案，再逐條回填並留下審閱摘要。"}, nil
	case "cancel-round":
		s.state.Prepared = ""
		return nil, s.save()
	}
	if err := s.connect(ctx, ""); err != nil {
		return nil, err
	}
	switch q.Action {
	case "refresh-sync-log":
		designMu.Lock()
		defer designMu.Unlock()
		return s.refreshSyncLog(ctx)
	case "download-safe":
		designMu.Lock()
		defer designMu.Unlock()
		summary, err := s.downloadSafe(ctx)
		if err != nil {
			return nil, err
		}
		items, err := s.downloadItems(ctx, nil)
		if err != nil {
			summary.ItemsError = err.Error()
		}
		summary.Items = items
		return summary, nil
	case "download-items":
		designMu.Lock()
		defer designMu.Unlock()
		return s.downloadItems(ctx, q.Decisions)
	case "preview-item-image":
		designMu.Lock()
		defer designMu.Unlock()
		return s.previewItemImage(ctx, q.ID, q.Stamp, q.Kind)
	case "upload-all":
		designMu.Lock()
		defer designMu.Unlock()
		items, err := s.uploadItems(ctx)
		if err != nil {
			return nil, err
		}
		s.skipSharedDrafts = true
		count, err := s.uploadChanges(ctx)
		if err != nil && items != 0 {
			err = fmt.Errorf("已上傳 %d 筆補充或設計稿，其他檔案提案未完成：%w", items, err)
		}
		return map[string]int{"count": count, "items": items}, err
	case "download":
		designMu.Lock()
		defer designMu.Unlock()
		return s.download(ctx, q.Stamp, q.UseCloud, q.KeepLocal)
	case "publish":
		designMu.Lock()
		defer designMu.Unlock()
		return s.publish(ctx, q.Stamp, q.Note)
	case "upload-proposal":
		designMu.Lock()
		defer designMu.Unlock()
		return s.uploadProposal(ctx, q.Stamp, q.Note, q.Selected)
	case "download-proposals":
		return s.downloadProposals(ctx)
	case "remote-copy":
		return s.copyRemoteForReview(ctx, q.Path)
	case "rotate-key":
		return s.rotateKey(ctx)
	default:
		return nil, errors.New("無法辨識協作操作")
	}
}

func (s *collabSession) copyRemoteForReview(ctx context.Context, name string) (any, error) {
	if !shareCollabFile(name, true) {
		return nil, errors.New("無法下載這個路徑")
	}
	head, err := s.remote.head(ctx)
	if err != nil {
		return nil, err
	}
	version, err := s.current(ctx, head)
	if err != nil {
		return nil, err
	}
	file, ok := version.Files[name]
	if !ok {
		return nil, errors.New("目前正式版沒有這個檔案")
	}
	data, err := s.file(ctx, head, file)
	if err != nil {
		return nil, err
	}
	local := collabLocal + "/review/" + version.ID + "/" + name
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
	case "join-package", "export-package", "upload-all", "download-safe", "download-items", "upload-proposal", "publish", "download", "refresh-sync-log":
		ctx = trackCollabTransfer(ctx)
		defer currentCollabTransfer.Store(nil)
	}
	result, err := s.action(ctx, q)
	if err != nil {
		s.logTransferFailure(q, err)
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
