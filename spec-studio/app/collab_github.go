package main

import (
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/url"
	"sort"
	"strings"
	"time"
)

var (
	errCollabMissing = errors.New("找不到線上資料")
	errCollabRace    = errors.New("GitHub 版本剛有更新，請重試")
)

type collabGitHubStatus int

func (s collabGitHubStatus) Error() string {
	return fmt.Sprintf("GitHub 操作失敗（HTTP %d）", s)
}

var errCollabNetwork = errors.New("GitHub 連線中斷，可保留目前內容後重試")

// GitHub's branch ref is advanced only after all encrypted blobs and the commit exist.
type collabRemote interface {
	head(context.Context) (string, error)
	read(context.Context, string, string) ([]byte, error)
	commit(context.Context, string, map[string]func() ([]byte, error)) error
}

type collabGitHub struct {
	base, token, branch string
	http                *http.Client
}

func newCollabGitHub(ctx context.Context, repo, credential string) (*collabGitHub, error) {
	g := &collabGitHub{
		base: "https://api.github.com/repos/" + repo, token: credential,
		http: &http.Client{
			Timeout:       120 * time.Second,
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		},
	}
	var info struct {
		Private       bool
		DefaultBranch string `json:"default_branch"`
	}
	if err := g.request(ctx, http.MethodGet, "", nil, &info); err != nil {
		return nil, err
	}
	if !info.Private || info.DefaultBranch == "" {
		return nil, errors.New("多人協作需要已初始化的 GitHub 私有儲存庫")
	}
	g.branch = info.DefaultBranch
	return g, nil
}

func (g *collabGitHub) call(ctx context.Context, method, path, accept string, in any) (*http.Response, error) {
	var body io.Reader
	if in != nil {
		data, err := json.Marshal(in)
		if err != nil {
			return nil, err
		}
		body = bytes.NewReader(data)
	}
	req, err := http.NewRequestWithContext(ctx, method, g.base+path, body)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Accept", accept)
	req.Header.Set("Authorization", "Bearer "+g.token)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-GitHub-Api-Version", "2022-11-28")
	res, err := g.http.Do(req)
	if err != nil {
		return nil, errCollabNetwork
	}
	if res.StatusCode >= 200 && res.StatusCode < 300 {
		return res, nil
	}
	res.Body.Close()
	if res.StatusCode == 429 || res.Header.Get("Retry-After") != "" ||
		(res.StatusCode == 403 && res.Header.Get("X-RateLimit-Remaining") == "0") {
		return nil, errors.New("GitHub 暫時限流，請稍後重試")
	}
	switch res.StatusCode {
	case 404:
		return nil, errCollabMissing
	case 401, 403:
		return nil, errors.New("GitHub 拒絕存取，請確認 token 有效且具該私有儲存庫的 Contents 讀寫權限")
	case 409:
		return nil, errCollabRace
	default:
		return nil, collabGitHubStatus(res.StatusCode)
	}
}

func (g *collabGitHub) request(ctx context.Context, method, path string, in, out any) error {
	return g.requestJSON(ctx, method, path, in, out, 8<<20)
}

func (g *collabGitHub) requestJSON(ctx context.Context, method, path string, in, out any, limit int64) error {
	var res *http.Response
	for attempt := 0; ; attempt++ {
		var err error
		res, err = g.call(ctx, method, path, "application/vnd.github+json", in)
		if err == nil {
			break
		}
		// Git object creation and non-forced updates to the same SHA can be retried.
		var status collabGitHubStatus
		transient := errors.Is(err, errCollabNetwork) || (errors.As(err, &status) && status >= 500 && status <= 504)
		if !transient || attempt == 2 {
			return err
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(time.Duration(attempt+1) * time.Second):
		}
	}
	defer res.Body.Close()
	if out == nil {
		return nil
	}
	return json.NewDecoder(io.LimitReader(res.Body, limit)).Decode(out)
}

func gitPath(value string) string {
	parts := strings.Split(value, "/")
	for j, part := range parts {
		parts[j] = url.PathEscape(part)
	}
	return strings.Join(parts, "/")
}

func (g *collabGitHub) head(ctx context.Context) (string, error) {
	var ref struct{ Object struct{ SHA string } }
	err := g.request(ctx, http.MethodGet, "/git/ref/heads/"+gitPath(g.branch), nil, &ref)
	if errors.Is(err, errCollabMissing) {
		return "", errors.New("找不到儲存庫預設分支，請先建立一筆初始提交")
	}
	return ref.Object.SHA, err
}

func (g *collabGitHub) read(ctx context.Context, head, path string) ([]byte, error) {
	var file struct {
		Type, SHA string
		Size      int
	}
	if err := g.request(ctx, http.MethodGet, "/contents/"+gitPath(path)+"?ref="+url.QueryEscape(head), nil, &file); err != nil {
		return nil, err
	}
	if file.Type != "file" || file.SHA == "" || file.Size < 0 || file.Size > maxCollabFile+64 {
		return nil, errors.New("GitHub 檔案資訊無效或超過協作上限")
	}
	// The Contents endpoint can re-encode binary data. The Git blob JSON returns the stored bytes.
	var blob struct{ Encoding, Content string }
	limit := int64(base64.StdEncoding.EncodedLen(file.Size))*2 + 4096
	if err := g.requestJSON(ctx, http.MethodGet, "/git/blobs/"+gitPath(file.SHA), nil, &blob, limit); err != nil {
		return nil, err
	}
	data, err := base64.StdEncoding.DecodeString(blob.Content)
	if err != nil || blob.Encoding != "base64" || len(data) != file.Size {
		return nil, errors.New("GitHub 檔案內容格式或大小不符")
	}
	return data, nil
}

func (g *collabGitHub) treeAt(ctx context.Context, commit string) (string, error) {
	var oldCommit struct{ Tree struct{ SHA string } }
	err := g.request(ctx, http.MethodGet, "/git/commits/"+commit, nil, &oldCommit)
	return oldCommit.Tree.SHA, err
}

func (g *collabGitHub) writeTree(ctx context.Context, base string, writes map[string]func() ([]byte, error)) (string, error) {
	paths := make([]string, 0, len(writes))
	for path := range writes {
		paths = append(paths, path)
	}
	sort.Strings(paths)
	tree := make([]map[string]string, 0, len(paths))
	reportCollabTransfer(ctx, "上傳加密資料", 0, len(paths))
	for index, path := range paths {
		data, err := writes[path]()
		if err != nil {
			return "", err
		}
		var blob struct{ SHA string }
		err = g.request(ctx, http.MethodPost, "/git/blobs", map[string]string{"encoding": "base64", "content": base64.StdEncoding.EncodeToString(data)}, &blob)
		if err != nil {
			return "", fmt.Errorf("上傳第 %d/%d 個物件：%w", index+1, len(paths), err)
		}
		tree = append(tree, map[string]string{"path": path, "type": "blob", "mode": "100644", "sha": blob.SHA})
		reportCollabTransfer(ctx, "上傳加密資料", index+1, len(paths))
		if len(paths) >= 100 && ((index+1)%100 == 0 || index+1 == len(paths)) {
			log.Printf("GitHub 協作：已上傳 %d/%d 個加密物件", index+1, len(paths))
		}
	}
	reportCollabTransfer(ctx, "完成線上提交", 0, 0)
	for start := 0; start < len(tree); start += 250 {
		end := min(start+250, len(tree))
		var result struct{ SHA string }
		if err := g.request(ctx, http.MethodPost, "/git/trees", map[string]any{"base_tree": base, "tree": tree[start:end]}, &result); err != nil {
			return "", fmt.Errorf("Git 檔案樹 %d/%d：%w", end, len(tree), err)
		}
		base = result.SHA
	}
	return base, nil
}

func (g *collabGitHub) writeCommit(ctx context.Context, parent, tree, message string) (string, error) {
	var result struct{ SHA string }
	err := g.request(ctx, http.MethodPost, "/git/commits", map[string]any{
		"tree": tree, "parents": []string{parent}, "message": message,
		"author":    map[string]string{"name": "spec-studio", "email": "spec-studio@users.noreply.github.com"},
		"committer": map[string]string{"name": "spec-studio", "email": "spec-studio@users.noreply.github.com"},
	}, &result)
	return result.SHA, err
}

func (g *collabGitHub) advance(ctx context.Context, parent, commit string) error {
	err := g.request(ctx, http.MethodPatch, "/git/refs/heads/"+gitPath(g.branch), map[string]any{"sha": commit, "force": false}, nil)
	if err != nil && !errors.Is(err, errCollabRace) {
		latest, checkErr := g.head(ctx)
		if checkErr == nil && latest == commit {
			return nil
		}
		if checkErr == nil && latest != parent {
			return errCollabRace
		}
	}
	return err
}

func (g *collabGitHub) commit(ctx context.Context, parent string, writes map[string]func() ([]byte, error)) error {
	base, err := g.treeAt(ctx, parent)
	if err != nil {
		return fmt.Errorf("讀取預設分支：%w", err)
	}
	tree, err := g.writeTree(ctx, base, writes)
	if err != nil {
		return fmt.Errorf("建立檔案樹：%w", err)
	}
	commit, err := g.writeCommit(ctx, parent, tree, "spec-studio collaboration")
	if err != nil {
		return fmt.Errorf("建立版本提交：%w", err)
	}
	if err := g.advance(ctx, parent, commit); err != nil {
		return fmt.Errorf("更新預設分支：%w", err)
	}
	return nil
}

func (g *collabGitHub) probe(ctx context.Context, project string) error {
	parent, err := g.head(ctx)
	if err != nil {
		return err
	}
	base, err := g.treeAt(ctx, parent)
	if err != nil {
		return err
	}
	name := "projects/" + project + "/connection-test/" + collabID()
	data := randomBytes(32)
	tree, err := g.writeTree(ctx, base, map[string]func() ([]byte, error){name: func() ([]byte, error) { return data, nil }})
	if err != nil {
		return fmt.Errorf("寫入 GitHub 測試檔：%w", err)
	}
	testCommit, err := g.writeCommit(ctx, parent, tree, "spec-studio connection test")
	if err != nil {
		return fmt.Errorf("提交 GitHub 測試檔：%w", err)
	}
	// Publish the cleanup commit in one update so the branch tip never includes the test file.
	cleanCommit, err := g.writeCommit(ctx, testCommit, base, "spec-studio connection test cleanup")
	if err != nil {
		return fmt.Errorf("移除 GitHub 測試檔：%w", err)
	}
	if err := g.advance(ctx, parent, cleanCommit); err != nil {
		return fmt.Errorf("驗證預設分支可寫入：%w", err)
	}
	read, err := g.read(ctx, testCommit, name)
	if err != nil {
		return fmt.Errorf("讀回 GitHub 測試檔：%w", err)
	}
	if !bytes.Equal(read, data) {
		return errors.New("GitHub 測試檔讀回內容不符")
	}
	return nil
}
