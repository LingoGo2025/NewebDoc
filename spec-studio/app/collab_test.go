package main

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"io"
	"io/fs"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"reflect"
	"strconv"
	"strings"
	"testing"
	"time"
)

func TestCollabJoinPackageUsesOfficialSnapshotAndDownloadsChanges(t *testing.T) {
	ctx := context.Background()
	cloud, invite := newTestCollabCloud(), testInvite()
	owner := openCollabTest(t, cloud, invite, "發起人")
	seedCollabProject(t, owner)
	localFile(t, owner, "scripts/review.js", "本機引擎")
	localFile(t, owner, "規範/README.md", "本機規範")
	localFile(t, owner, "AGENTS.md", "本機 AI 入口")
	localFile(t, owner, ".claude/skills/spec-change/SKILL.md", "專案 Skill")
	first := publishTest(t, owner)
	head, _ := cloud.head(ctx)
	version, err := owner.current(ctx, head)
	if err != nil {
		t.Fatal(err)
	}
	localFile(t, owner, "畫面與流程文字規格.md", "尚未發布的文字")
	launcherDir := t.TempDir()
	for _, name := range collabLauncherNames {
		if err := os.WriteFile(filepath.Join(launcherDir, name), []byte("launcher"), 0o755); err != nil {
			t.Fatal(err)
		}
	}
	var output bytes.Buffer
	archive := zip.NewWriter(&output)
	if err := owner.writePackage(ctx, archive, launcherDir, "NWP3_SA", head, version, "test-fixture-token"); err != nil {
		t.Fatal(err)
	}
	if err := archive.Close(); err != nil {
		t.Fatal(err)
	}
	zipped, err := zip.NewReader(bytes.NewReader(output.Bytes()), int64(output.Len()))
	if err != nil {
		t.Fatal(err)
	}
	member := openCollabTest(t, cloud, invite, "")
	for _, entry := range zipped.File {
		name, ok := strings.CutPrefix(entry.Name, "NWP3_SA/"+namedWorkspace(projectName(owner.root.Name()))+"/")
		if !ok {
			continue
		}
		if name != collabJoinFile && !shareCollabFile(name, false) {
			t.Fatalf("加入包含有非正式檔案 %s", name)
		}
		file, err := entry.Open()
		if err != nil {
			t.Fatal(err)
		}
		data, err := io.ReadAll(file)
		file.Close()
		if err != nil {
			t.Fatal(err)
		}
		localFile(t, member, name, string(data))
	}
	assertLocal(t, member, "畫面與流程文字規格.md", "共有規格")
	assertLocal(t, member, "scripts/review.js", "本機引擎")
	assertLocal(t, member, "規範/README.md", "本機規範")
	assertLocal(t, member, "AGENTS.md", "本機 AI 入口")
	assertLocal(t, member, ".claude/skills/spec-change/SKILL.md", "專案 Skill")
	settings, err := readCollabPackage(member.root)
	if err != nil {
		t.Fatal(err)
	}
	_, seed, err := settings.seed()
	if err != nil || seed.ID != first.Version {
		t.Fatal("加入包版本驗證失敗", err)
	}
	localFile(t, owner, "畫面與流程文字規格.md", "後續正式規格")
	if err := owner.root.Remove("screens/A02.svg"); err != nil {
		t.Fatal(err)
	}
	second := publishTest(t, owner)
	localFile(t, member, "網站地圖.md", "成員自己的草稿")
	cloud.reads = nil
	result, err := member.syncPackage(ctx, "成員姓名", seed)
	if err != nil || result.Version != second.Version || result.Downloaded != 2 || len(result.Conflicts) != 0 {
		t.Fatalf("差異同步結果 %+v，錯誤 %v", result, err)
	}
	if member.state.Author != "成員姓名" || len(cloud.reads) != 2 {
		t.Fatalf("預期只讀取版本清單及一份檔案，讀取 %d 次", len(cloud.reads))
	}
	assertLocal(t, member, "畫面與流程文字規格.md", "後續正式規格")
	assertLocal(t, member, "網站地圖.md", "成員自己的草稿")
	if _, err := member.root.Stat("screens/A02.svg"); !errors.Is(err, fs.ErrNotExist) {
		t.Fatal("未更新的本機副本應套用線上刪除")
	}
}

func TestSharedSyncActivityShowsAnotherMembersDownload(t *testing.T) {
	ctx := context.Background()
	cloud, invite := newTestCollabCloud(), testInvite()
	owner := openCollabTest(t, cloud, invite, "整理者")
	member := openCollabTest(t, cloud, invite, "同事")
	seedCollabProject(t, owner)
	publishTest(t, owner)
	downloadTest(t, member)
	if _, err := member.shareActivity(ctx); err != nil {
		t.Fatal(err)
	}
	if _, err := member.shareActivity(ctx); err != nil {
		t.Fatal(err)
	}
	if err := owner.fetchSyncHistory(ctx); err != nil {
		t.Fatal(err)
	}
	count := 0
	for _, entry := range owner.state.Activity {
		if entry.Kind == "download" && entry.Author == "同事" {
			count++
			if len(entry.Details) == 0 || entry.Details[0].Author != "整理者" {
				t.Fatalf("下載紀錄遺失資料來源：%+v", entry)
			}
		}
	}
	if count != 1 {
		t.Fatalf("預期只有一筆同事的下載紀錄，收到 %d 筆", count)
	}
}

func TestCollabHistoryListsOnlyChangedMarkdownPages(t *testing.T) {
	cloud, invite := newTestCollabCloud(), testInvite()
	owner := openCollabTest(t, cloud, invite, "整理者")
	member := openCollabTest(t, cloud, invite, "成員")
	seedCollabProject(t, owner)
	const spec = "畫面與流程文字規格.md"
	localFile(t, owner, spec, "### A01｜首頁\n原樣\n### A02｜登入\n原文字\n")
	publishTest(t, owner)
	downloadTest(t, member)
	localFile(t, owner, spec, "### A01｜首頁\n原樣\n### A02｜登入\n修改文字\n")
	publishTest(t, owner)
	downloadTest(t, member)
	for _, session := range []*collabSession{owner, member} {
		entry := session.state.Activity[len(session.state.Activity)-1]
		if len(entry.Details) != 1 || entry.Details[0].Page != "A02" || entry.Details[0].Kind != "更新" {
			t.Fatalf("紀錄應只顯示異動的 A02：%+v", entry.Details)
		}
	}
	if _, err := owner.proposalActivityDetails("invalid"); err == nil {
		t.Fatal("明細接受了無效的提案編號")
	}
}

type testCollabCloud struct {
	latest       int
	revisions    []map[string][]byte
	fail         bool
	lostResponse bool
	reads        []string
}

func newTestCollabCloud() *testCollabCloud {
	return &testCollabCloud{revisions: []map[string][]byte{{}}}
}

func (m *testCollabCloud) head(context.Context) (string, error) {
	return strconv.Itoa(m.latest), nil
}

func (m *testCollabCloud) read(_ context.Context, head, path string) ([]byte, error) {
	m.reads = append(m.reads, path)
	index, err := strconv.Atoi(head)
	if err != nil || index < 0 || index >= len(m.revisions) {
		return nil, errCollabMissing
	}
	data, ok := m.revisions[index][path]
	if !ok {
		return nil, errCollabMissing
	}
	return data, nil
}

func (m *testCollabCloud) commit(ctx context.Context, parent string, writes map[string]func() ([]byte, error)) error {
	if parent != strconv.Itoa(m.latest) {
		return errCollabRace
	}
	next := map[string][]byte{}
	for path, data := range m.revisions[m.latest] {
		next[path] = data
	}
	for path, makeData := range writes {
		data, err := makeData()
		if err != nil {
			return err
		}
		next[path] = data
		if m.fail {
			return errors.New("連線中斷")
		}
	}
	m.latest++
	m.revisions = append(m.revisions, next)
	if m.lostResponse {
		return errors.New("沒有收到回覆")
	}
	return nil
}

func openCollabTest(t *testing.T, cloud collabRemote, invite collabInvite, author string) *collabSession {
	t.Helper()
	root, err := os.OpenRoot(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { root.Close() })
	s := &collabSession{root: root, remote: cloud, invite: invite, device: collabID(), state: collabState{
		Project: invite.Project, Repo: invite.Repo, Author: author, Base: map[string]collabFile{},
	}}
	return s
}

func localFile(t *testing.T, s *collabSession, name, text string) {
	t.Helper()
	if err := collabWrite(s.root, name, []byte(text), 0o600); err != nil {
		t.Fatal(err)
	}
}

func assertLocal(t *testing.T, s *collabSession, name, want string) {
	t.Helper()
	data, err := s.root.ReadFile(name)
	if err != nil || string(data) != want {
		t.Fatalf("%s=%q err=%v, want %q", name, data, err, want)
	}
}

func seedCollabProject(t *testing.T, s *collabSession) {
	t.Helper()
	localFile(t, s, "index.html", "<html>PROJECT_PRIVATE_TITLE</html>")
	localFile(t, s, "project.json", `{"name":"PROJECT_PRIVATE_TITLE","kit":{"path":"/local/MACHINE_PATH"}}`)
	localFile(t, s, "畫面與流程文字規格.md", "共有規格")
	localFile(t, s, "網站地圖.md", "共有地圖")
	localFile(t, s, "screens/A02.svg", "<svg>圖稿</svg>")
	localFile(t, s, ".engine_backup/draft.md", "SKIP_ME")
	localFile(t, s, "參考資料/需求.md", "SKIP_ME")
	localFile(t, s, "assets/fill_pending.js", `window.FILL_PENDING={"notes":{"A02":{"before":[],"notes":["LOCAL_NOTE"]}}};`)
}

func publishTest(t *testing.T, s *collabSession) collabPlan {
	t.Helper()
	ctx := context.Background()
	preview, err := s.publish(ctx, "", "")
	if err != nil {
		t.Fatal(err)
	}
	result, err := s.publish(ctx, preview.Stamp, "正式發布")
	if err != nil {
		t.Fatal(err)
	}
	return result
}

func downloadTest(t *testing.T, s *collabSession) pullSummary {
	t.Helper()
	pulled, err := s.pull(context.Background(), nil)
	if err != nil {
		t.Fatal(err)
	}
	return pulled
}

func syncTest(t *testing.T, s *collabSession) syncSummary {
	t.Helper()
	result := s.sync(context.Background(), nil, nil, true)
	if result.Stopped != "" || result.HistoryError != "" {
		t.Fatalf("%s 同步未完成：%+v", s.state.Author, result)
	}
	return result
}

// legacyProposalTest 以 0.80 以前的格式放一份尚未處理的提案到線上。
func legacyProposalTest(t *testing.T, s *collabSession, files map[string]string) collabProposal {
	t.Helper()
	ctx := context.Background()
	head, err := s.remote.head(ctx)
	if err != nil {
		t.Fatal(err)
	}
	ids, err := s.inbox(ctx, head)
	if err != nil {
		t.Fatal(err)
	}
	proposal := collabProposal{ID: collabID(), Version: s.state.Version, Author: s.state.Author, Device: s.device, At: time.Now().UTC()}
	writes := map[string]func() ([]byte, error){}
	for name, text := range files {
		entry := collabFile{Object: collabID(), Hash: collabHash([]byte(text)), Size: len(text)}
		s.put(writes, s.invite.objectPath(entry.Object), func() ([]byte, error) { return []byte(text), nil })
		proposal.Changes = append(proposal.Changes, collabChange{Path: name, After: entry})
	}
	s.putJSON(writes, "proposals/"+proposal.ID, proposal)
	s.putJSON(writes, collabInbox, append(ids, proposal.ID))
	if err := s.remote.commit(ctx, head, writes); err != nil {
		t.Fatal(err)
	}
	return proposal
}

func testInvite() collabInvite {
	return collabInvite{collabFormat, "team/test", collabID(), randomBytes(32)}
}

func TestCollabTrialLifecycle(t *testing.T) {
	ctx := context.Background()
	cloud := newTestCollabCloud()
	invite := testInvite()
	owner := openCollabTest(t, cloud, invite, "整理者")
	member := openCollabTest(t, cloud, invite, "甲")
	fresh := openCollabTest(t, cloud, invite, "乙")
	seedCollabProject(t, owner)
	publishTest(t, owner)

	for path, body := range cloud.revisions[cloud.latest] {
		if strings.Contains(path, "規格") || bytes.Contains(body, []byte("PROJECT_PRIVATE_TITLE")) ||
			bytes.Contains(body, []byte("SKIP_ME")) || bytes.Contains(body, []byte("MACHINE_PATH")) ||
			bytes.Contains(body, []byte("LOCAL_NOTE")) {
			t.Fatalf("公開的協作資料包含明文：%s", path)
		}
	}
	head, _ := cloud.head(ctx)
	version, err := owner.current(ctx, head)
	if err != nil || len(version.Files) != 5 {
		t.Fatalf("初版檔案: %+v %v", version.Files, err)
	}
	other := *fresh
	other.invite.Key = randomBytes(32)
	if _, err := other.current(ctx, head); err == nil {
		t.Fatal("錯誤金鑰可以解密")
	}
	if _, err := decodeCollabInvite(invite.encode()); err != nil {
		t.Fatal(err)
	}

	seedCollabProject(t, member)
	localFile(t, member, "畫面與流程文字規格.md", "甲的本機草稿")
	cloud.reads = nil
	downloadTest(t, member)
	for _, read := range cloud.reads {
		if strings.Contains(read, "/objects/") {
			t.Fatal("相同檔案被重新下載")
		}
	}
	assertLocal(t, member, "畫面與流程文字規格.md", "甲的本機草稿")
	if !bytes.Contains(mustLocal(t, member, "project.json"), []byte("MACHINE_PATH")) {
		t.Fatal("本機設定遺失")
	}
	downloadTest(t, fresh)
	if _, err := fresh.root.Stat(collabDraft); !errors.Is(err, fs.ErrNotExist) {
		t.Fatal("初版包含本機草稿")
	}
	localFile(t, fresh, collabDraft, `window.FILL_PENDING={"notes":{"A02":{"before":[],"notes":["乙的意見"]}}};`)
	localFile(t, member, collabDraft, `window.FILL_PENDING={"notes":{"A02":{"before":[],"notes":["甲的意見"]}}};`)

	head, _ = cloud.head(ctx)
	before, _ := owner.current(ctx, head)
	if result := member.sync(ctx, nil, nil, true); len(result.Download.Conflicts) != 1 || result.Published != "" || result.UploadedItems != 1 {
		t.Fatalf("同一段兩邊都改過時應先確認，補充仍要送出：%+v", result)
	}
	if result := syncTest(t, fresh); result.Published != "" || result.UploadedItems != 1 || result.Items.Applied != 1 {
		t.Fatalf("只有補充時不需要產生新版本：%+v", result)
	}
	head, _ = cloud.head(ctx)
	if after, err := owner.current(ctx, head); err != nil || after.ID != before.ID {
		t.Fatalf("補充不應改變專案版本：%v", err)
	}
	syncTest(t, owner)
	notes := strings.Join(itemTestDraft(t, owner).Notes["A02"].Notes, "、")
	if !strings.Contains(notes, "甲的意見") || !strings.Contains(notes, "乙的意見") || !strings.Contains(notes, "LOCAL_NOTE") {
		t.Fatalf("應收到每位成員的補充：%s", notes)
	}
	assertLocal(t, owner, "畫面與流程文字規格.md", "共有規格")

	// 任何成員都能讓 AI 改完後直接同步，其他人立即可用。
	localFile(t, fresh, "畫面與流程文字規格.md", "乙的 AI 改完的內容")
	published := syncTest(t, fresh)
	if published.Published == "" || published.Uploaded != 1 {
		t.Fatalf("成員的修改應直接成為最新版：%+v", published)
	}
	cloud.reads = nil
	downloadTest(t, owner)
	if len(cloud.reads) != 2 {
		t.Fatalf("只需讀取清單與已更新檔案：%v", cloud.reads)
	}
	assertLocal(t, owner, "畫面與流程文字規格.md", "乙的 AI 改完的內容")
	pulled := downloadTest(t, member)
	assertLocal(t, member, "畫面與流程文字規格.md", "甲的本機草稿")
	if len(pulled.Conflicts) != 1 || len(pulled.Conflicts[0].Chunks) != 1 {
		t.Fatalf("應列出要確認的內容：%+v", pulled.Conflicts)
	}
	chunk := pulled.Conflicts[0].Chunks[0]
	if _, err := member.pull(ctx, []mergeChoice{{Path: pulled.Conflicts[0].Path, ID: collabID(), Use: "cloud"}}); err == nil {
		t.Fatal("過期的選擇不應套用")
	}
	if _, err := member.pull(ctx, []mergeChoice{{Path: pulled.Conflicts[0].Path, ID: chunk.ID, Use: "cloud"}}); err != nil {
		t.Fatal(err)
	}
	assertLocal(t, member, "畫面與流程文字規格.md", "乙的 AI 改完的內容")
}

func mustLocal(t *testing.T, s *collabSession, name string) []byte {
	t.Helper()
	data, err := s.root.ReadFile(name)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func TestCollabRetryAndStalePublication(t *testing.T) {
	ctx := context.Background()
	cloud := newTestCollabCloud()
	invite := testInvite()
	a := openCollabTest(t, cloud, invite, "甲")
	b := openCollabTest(t, cloud, invite, "乙")
	seedCollabProject(t, a)
	publishTest(t, a)
	downloadTest(t, b)
	localFile(t, b, "網站地圖.md", "乙的修改")
	cloud.fail = true
	if result := b.sync(ctx, nil, nil, true); result.Stopped == "" || result.Published != "" {
		t.Fatalf("連線中斷應說明未完成：%+v", result)
	}
	if len(pendingObjects) == 0 {
		t.Fatal("中斷後應記下已準備的物件，重試時沿用")
	}
	cloud.fail, cloud.lostResponse = false, true
	if result := b.sync(ctx, nil, nil, true); result.Published == "" {
		t.Fatalf("回覆遺失但線上已更新，應視為完成：%+v", result)
	}
	cloud.lostResponse = false
	if result := syncTest(t, b); result.Published != "" {
		t.Fatal("重試不應重複產生版本")
	}
	for key := range pendingObjects {
		if strings.HasPrefix(key, invite.Project) {
			t.Fatal("完成後應清除待重試的物件")
		}
	}

	localFile(t, a, "畫面與流程文字規格.md", "甲的修改")
	plan, err := a.publish(ctx, "", "")
	if !errors.Is(err, errCollabStale) {
		t.Fatalf("線上有新內容時要先合併：%+v %v", plan, err)
	}
	if result := syncTest(t, a); result.Published == "" || result.Download.Count != 1 {
		t.Fatalf("同步應先取得乙的修改再送出：%+v", result)
	}
	syncTest(t, b)
	for _, s := range []*collabSession{a, b} {
		assertLocal(t, s, "網站地圖.md", "乙的修改")
		assertLocal(t, s, "畫面與流程文字規格.md", "甲的修改")
	}
}

func TestCollabInstallRollbackAndLocalDeletion(t *testing.T) {
	cloud := newTestCollabCloud()
	s := openCollabTest(t, cloud, testInvite(), "甲")
	localFile(t, s, "index.html", "舊版")
	localFile(t, s, "網站地圖.md", "本機")
	local, err := collabInventory(s.root, false)
	if err != nil {
		t.Fatal(err)
	}
	messages := map[string]func() ([]byte, error){
		"index.html": func() ([]byte, error) { return []byte("新版"), nil },
		"網站地圖.md":    func() ([]byte, error) { return nil, errors.New("下載中斷") },
	}
	if err := installCollabFiles(s.root, messages, local, s.state); err == nil {
		t.Fatal("未模擬下載失敗")
	}
	assertLocal(t, s, "index.html", "舊版")
	assertLocal(t, s, "網站地圖.md", "本機")
	if got := collabCompare(local, map[string]collabFile{}, local); len(got) != 2 || got[0].Kind != "local" {
		t.Fatalf("本機刪除被視作缺檔：%v", got)
	}

	localFile(t, s, collabTransaction+"/journal.json", `[{"name":"index.html","old":true,"new":true}]`)
	localFile(t, s, collabTransaction+"/old/index.html", "復原版")
	if err := recoverCollabTransaction(s.root); err != nil {
		t.Fatal(err)
	}
	assertLocal(t, s, "index.html", "復原版")
}

func TestCollabGitHubAtomicCommitProtocol(t *testing.T) {
	type observedRequest struct{ Method, Path string }
	var calls []observedRequest
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls = append(calls, observedRequest{r.Method, r.URL.Path})
		if r.Header.Get("Authorization") != "Bearer fake-fixture-key" {
			t.Error("缺少測試授權")
		}
		w.Header().Set("Content-Type", "application/json")
		switch {
		case r.URL.Path == "/git/commits/old":
			io.WriteString(w, `{"tree":{"sha":"base"}}`)
		case r.URL.Path == "/git/blobs":
			var data map[string]string
			json.NewDecoder(r.Body).Decode(&data)
			if data["content"] != "Y2lwaGVy" || data["encoding"] != "base64" {
				t.Error(data)
			}
			io.WriteString(w, `{"sha":"blob"}`)
		case r.URL.Path == "/git/trees":
			var data struct {
				Base string `json:"base_tree"`
				Tree []map[string]string
			}
			json.NewDecoder(r.Body).Decode(&data)
			if data.Base != "base" || data.Tree[0]["sha"] != "blob" {
				t.Error(data)
			}
			io.WriteString(w, `{"sha":"next-tree"}`)
		case r.URL.Path == "/git/commits":
			io.WriteString(w, `{"sha":"next"}`)
		case r.URL.Path == "/git/refs/heads/main":
			var data map[string]any
			json.NewDecoder(r.Body).Decode(&data)
			if data["force"] != false || data["sha"] != "next" {
				t.Error(data)
			}
		default:
			t.Error("意外的請求", r.URL.Path)
			w.WriteHeader(404)
		}
	}))
	defer server.Close()
	g := collabGitHub{base: server.URL, token: "fake-fixture-key", branch: "main", http: server.Client()}
	err := g.commit(context.Background(), "old", map[string]func() ([]byte, error){"projects/id/current": func() ([]byte, error) { return []byte("cipher"), nil }})
	if err != nil {
		t.Fatal(err)
	}
	if len(calls) != 5 || calls[4].Method != "PATCH" {
		t.Fatalf("整版需由一次更新正式分支發布：%v", calls)
	}
}

func TestCollabGitHubConnectionProbe(t *testing.T) {
	project := testInvite().Project
	var contents []byte
	var probePath string
	blobs, updates := 0, 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.URL.Path == "/git/ref/heads/main":
			io.WriteString(w, `{"object":{"sha":"original"}}`)
		case r.URL.Path == "/git/commits/original":
			io.WriteString(w, `{"tree":{"sha":"original-tree"}}`)
		case r.URL.Path == "/git/blobs":
			blobs++
			if blobs == 1 {
				w.WriteHeader(http.StatusBadGateway)
				return
			}
			var body map[string]string
			json.NewDecoder(r.Body).Decode(&body)
			contents, _ = base64.StdEncoding.DecodeString(body["content"])
			if len(contents) != 32 {
				t.Error("測試檔應只有 32 bytes")
			}
			io.WriteString(w, `{"sha":"probe-blob"}`)
		case r.URL.Path == "/git/trees":
			var body struct {
				Tree []map[string]string
			}
			json.NewDecoder(r.Body).Decode(&body)
			probePath = body.Tree[0]["path"]
			if !strings.HasPrefix(probePath, "projects/"+project+"/connection-test/") {
				t.Error("測試檔應位於指定專案路徑")
			}
			io.WriteString(w, `{"sha":"probe-tree"}`)
		case r.URL.Path == "/git/commits":
			var body struct {
				Tree    string
				Parents []string
			}
			json.NewDecoder(r.Body).Decode(&body)
			if body.Tree == "probe-tree" && reflect.DeepEqual(body.Parents, []string{"original"}) {
				io.WriteString(w, `{"sha":"probe-commit"}`)
			} else if body.Tree == "original-tree" && reflect.DeepEqual(body.Parents, []string{"probe-commit"}) {
				io.WriteString(w, `{"sha":"cleanup-commit"}`)
			} else {
				t.Error("清理提交必須沿用原本的檔案樹", body)
				w.WriteHeader(400)
			}
		case r.URL.Path == "/contents/"+probePath && r.URL.Query().Get("ref") == "probe-commit":
			io.WriteString(w, `{"type":"file","sha":"probe-blob","size":32,"encoding":"base64","content":"cmVlZW5jb2RlZA=="}`)
		case r.URL.Path == "/git/blobs/probe-blob":
			json.NewEncoder(w).Encode(map[string]string{"encoding": "base64", "content": base64.StdEncoding.EncodeToString(contents)})
		case r.URL.Path == "/git/refs/heads/main" && r.Method == http.MethodPatch:
			updates++
			var body map[string]any
			json.NewDecoder(r.Body).Decode(&body)
			if body["sha"] != "cleanup-commit" || body["force"] != false {
				t.Error("只允許發布清理後的提交", body)
			}
		default:
			t.Error("意外的請求", r.Method, r.URL.Path)
			w.WriteHeader(404)
		}
	}))
	defer server.Close()
	g := collabGitHub{base: server.URL, token: "fake-fixture-key", branch: "main", http: server.Client()}
	if err := g.probe(context.Background(), project); err != nil {
		t.Fatal(err)
	}
	if blobs != 2 || updates != 1 {
		t.Fatalf("應重試一次 502，並只更新一次分支，實際物件 %d、分支 %d", blobs, updates)
	}
}

func TestCollabLocalSafety(t *testing.T) {
	s := openCollabTest(t, newTestCollabCloud(), testInvite(), "甲")
	outside := filepath.Join(t.TempDir(), "private.md")
	if err := os.WriteFile(outside, []byte("私有檔案"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(outside, filepath.Join(s.root.Name(), "linked.md")); err != nil {
		t.Skip(err)
	}
	if _, err := collabLocalBytes(s.root, "linked.md"); err == nil {
		t.Fatal("協作意外讀取符號連結")
	}
	for _, name := range []string{"../private.md", "assets/.ssh/id_rsa", "assets/credentials.json", ".ssk-collab/state.json", "scripts/secret.pem", "重建/session.json"} {
		if shareCollabFile(name, true) {
			t.Fatalf("協作意外接受 %s", name)
		}
	}
}

func TestCollabUploadExcludesToolsAndDownloadKeepsLocalTools(t *testing.T) {
	cloud := newTestCollabCloud()
	invite := testInvite()
	owner := openCollabTest(t, cloud, invite, "整理者")
	member := openCollabTest(t, cloud, invite, "同事")
	seedCollabProject(t, owner)
	skill := ".claude/skills/spec-change/SKILL.md"
	localFile(t, owner, skill, "專案 Skill")
	localFile(t, owner, ".claude/settings.json", "本機設定")
	localFile(t, owner, ".claude/skills/custom/SKILL.md", "自訂 Skill")
	localFile(t, owner, "scripts/review.js", "本機工具")
	localFile(t, owner, "規範/README.md", "本機規範")
	localFile(t, owner, "AGENTS.md", "本機 AI 入口")
	localFile(t, member, skill, "同事的 Skill")
	publishTest(t, owner)
	head, _ := cloud.head(context.Background())
	version, err := owner.current(context.Background(), head)
	if err != nil {
		t.Fatal(err)
	}
	for name := range version.Files {
		if isCollabTool(name) {
			t.Fatalf("工具進入線上正式版：%s", name)
		}
	}
	// Simulate an older release that had the skill in its formal snapshot.
	oldSkill := []byte("舊版正式版裡的 Skill")
	entry := collabFile{Object: collabID(), Hash: collabHash(oldSkill), Size: len(oldSkill)}
	version.Files[skill] = entry
	writes := map[string]func() ([]byte, error){}
	owner.put(writes, owner.invite.objectPath(entry.Object), func() ([]byte, error) { return oldSkill, nil })
	owner.putJSON(writes, collabCurrent, version)
	if err := cloud.commit(context.Background(), head, writes); err != nil {
		t.Fatal(err)
	}
	downloadTest(t, member)
	assertLocal(t, member, skill, "同事的 Skill")
	publishTest(t, owner)
	downloadTest(t, member)
	assertLocal(t, member, skill, "同事的 Skill")
}

func TestCollabKeyRotationKeepsActiveProjectAndProposals(t *testing.T) {
	ctx := context.Background()
	cloud := newTestCollabCloud()
	invite := testInvite()
	owner := openCollabTest(t, cloud, invite, "整理者")
	member := openCollabTest(t, cloud, invite, "甲")
	seedCollabProject(t, owner)
	publishTest(t, owner)
	downloadTest(t, member)
	localFile(t, member, "網站地圖.md", "金鑰更換前提出")
	proposal := legacyProposalTest(t, member, map[string]string{"網站地圖.md": "金鑰更換前提出"})
	next := invite
	next.Key = randomBytes(32)
	rotated, err := owner.rotateRemote(ctx, next)
	if err != nil {
		t.Fatal(err)
	}
	head, _ := cloud.head(ctx)
	if _, err := owner.current(ctx, head); err == nil {
		t.Fatal("舊金鑰仍可讀取目前正式版")
	}
	fresh := openCollabTest(t, cloud, next, "乙")
	if again, err := owner.rotateRemote(ctx, next); err != nil || again.ID != rotated.ID {
		t.Fatalf("更換重試: %+v %v", again, err)
	}
	downloadTest(t, fresh)
	assertLocal(t, fresh, "網站地圖.md", "共有地圖")
	head, _ = cloud.head(ctx)
	items, err := fresh.downloadProposalsAt(ctx, head)
	if err != nil || len(items) != 1 || items[0].ID != proposal.ID {
		t.Fatalf("新金鑰未保留提案：%+v %v", items, err)
	}
	assertLocal(t, fresh, collabLocal+"/proposals/"+proposal.ID+"/after/網站地圖.md", "金鑰更換前提出")
	member.invite = next
	downloadTest(t, member)
	assertLocal(t, member, "網站地圖.md", "金鑰更換前提出")
	if member.state.Base["網站地圖.md"].Object != rotated.Files["網站地圖.md"].Object {
		t.Fatal("本機草稿未沿用新金鑰的共同版本")
	}
}

func TestCollabPortalIsolation(t *testing.T) {
	previousOrigin, previousToken, previousCollabToken, previousRoot := origin, token, collabToken, root
	origin, token, collabToken = "http://127.0.0.1:4567", "project-window", "isolated-credential-window"
	root = t.TempDir()
	t.Cleanup(func() {
		origin, token, collabToken, root = previousOrigin, previousToken, previousCollabToken, previousRoot
	})
	response := httptest.NewRecorder()
	handle(response, httptest.NewRequest(http.MethodGet, "http://localhost:4567/__app/collab-page", nil))
	if response.Code != 200 || !strings.Contains(response.Body.String(), collabToken) || !strings.Contains(response.Header().Get("Content-Security-Policy"), "frame-ancestors 'none'") {
		t.Fatal("本機協作頁沒有獨立的存取保護")
	}
	workspace := httptest.NewRecorder()
	handle(workspace, httptest.NewRequest(http.MethodGet, workspaceURL(), nil))
	body := workspace.Body.String()
	csp := workspace.Header().Get("Content-Security-Policy")
	if workspace.Code != 200 || !strings.Contains(body, `<iframe class="ssk-workspace-document"`) ||
		!strings.Contains(body, origin+"/index.html?ssk-workspace=1") || strings.Contains(body, "allow-top-navigation") ||
		!strings.Contains(csp, "frame-ancestors 'none'") || !strings.Contains(csp, "frame-src "+origin) {
		t.Fatal("工作區應限制設計內容在獨立來源的子頁面")
	}
	document := httptest.NewRecorder()
	handle(document, httptest.NewRequest(http.MethodGet, origin+"/index.html?ssk-workspace=1", nil))
	if document.Code != 200 || strings.Contains(document.Body.String(), collabToken) ||
		document.Header().Get("Content-Security-Policy") != "frame-ancestors "+collaborationOrigin() {
		t.Fatal("設計文件不應持有協作憑證，且只允許 App 工作區嵌入")
	}
	for _, tc := range []struct{ route, origin, token string }{
		{"http://127.0.0.1:4567/__app/collaboration", origin, token},
		{"http://localhost:4567/__app/collaboration", origin, collabToken},
		{"http://localhost:4567/__app/collaboration", collaborationOrigin(), token},
	} {
		req := httptest.NewRequest(http.MethodPost, tc.route, strings.NewReader(`{"action":"status"}`))
		req.Header.Set("Origin", tc.origin)
		req.Header.Set("X-SSK-Token", tc.token)
		req.Header.Set("Content-Type", "application/json")
		rec := httptest.NewRecorder()
		handle(rec, req)
		if rec.Code == 200 {
			t.Fatalf("非協作頁取得憑證操作權：%+v", tc)
		}
	}
}

func TestCollabSyncSharesOnceAndPreservesConflicts(t *testing.T) {
	ctx := context.Background()
	cloud, invite := newTestCollabCloud(), testInvite()
	owner := openCollabTest(t, cloud, invite, "發起人")
	owner.state.NewProject = true
	seedCollabProject(t, owner)
	first := syncTest(t, owner)
	if first.Published == "" || first.UploadedItems != 1 {
		t.Fatalf("第一版及補充應在同一次同步完成：%+v", first)
	}
	svg := "screens/A02.svg"
	localFile(t, owner, svg, "<svg>發起人修改</svg>")
	second := syncTest(t, owner)
	if second.Published == "" || second.Published == first.Published || second.Uploaded != 1 {
		t.Fatalf("應送出本機更動：%+v", second)
	}
	head := cloud.latest
	if repeated := syncTest(t, owner); repeated.Published != "" || cloud.latest != head {
		t.Fatalf("沒有更動時不應再寫入線上：%+v", repeated)
	}
	member := openCollabTest(t, cloud, invite, "成員")
	syncTest(t, member)
	localFile(t, member, svg, "<svg>成員草稿</svg>")
	localFile(t, owner, svg, "<svg>線上新版</svg>")
	latest := syncTest(t, owner)
	conflict := member.sync(ctx, nil, nil, true)
	if conflict.Stopped == "" || len(conflict.Download.Conflicts) != 1 || conflict.Published != "" {
		t.Fatalf("衝突時應保留本機內容：%+v", conflict)
	}
	assertLocal(t, member, svg, "<svg>成員草稿</svg>")
	revision, _ := cloud.head(ctx)
	if current, err := owner.current(ctx, revision); err != nil || current.ID != latest.Published {
		t.Fatalf("還沒確認前不應改寫線上內容：%v", err)
	}
	item := conflict.Download.Conflicts[0]
	if item.Kind != "file" {
		t.Fatalf("圖檔應整張選擇：%+v", item)
	}
	resolved := member.sync(ctx, []mergeChoice{{Path: item.Path, ID: item.Chunks[0].ID, Use: "local"}}, nil, true)
	if resolved.Stopped != "" || resolved.Published == "" {
		t.Fatalf("確認後應在同一次同步送出：%+v", resolved)
	}
	syncTest(t, owner)
	assertLocal(t, owner, svg, "<svg>成員草稿</svg>")
}

func TestCollabMemberResetUsesOnlyLocalState(t *testing.T) {
	ctx := context.Background()
	for _, creator := range []string{"", collabID()} {
		member := openCollabTest(t, nil, testInvite(), "成員")
		member.state.CreatorDevice, member.state.Version = creator, collabID()
		if err := member.save(); err != nil {
			t.Fatal(err)
		}
		localFile(t, member, collabLocal+"/review/draft", "比對用的副本")
		localFile(t, member, "index.html", "本機文件")
		if _, err := member.action(ctx, collabRequest{Action: "reset", ID: member.state.Project, Note: "重設專案協作"}); err == nil {
			t.Fatal("其他主機或舊連線無法進行線上重設")
		}
		if _, err := member.action(ctx, collabRequest{Action: "reset", ID: member.state.Project, Note: "斷開連線"}); err != nil {
			t.Fatal(err)
		}
		state, err := readCollabState(member.root)
		if err != nil || state.Project != "" || len(state.Activity) != 0 {
			t.Fatalf("應清除紀錄並斷線：%+v %v", state, err)
		}
		if _, err := member.root.Stat(collabLocal + "/review"); !errors.Is(err, fs.ErrNotExist) {
			t.Fatal("應清除比對用的副本", err)
		}
		assertLocal(t, member, "index.html", "本機文件")
	}
}

type testResetRemote struct {
	collabRemote
	removed string
}

func (r *testResetRemote) removeProject(_ context.Context, project string) error {
	r.removed = project
	return nil
}

func TestCollabCreatorResetResumesWithSameReplacementKey(t *testing.T) {
	ctx := context.Background()
	invite := testInvite()
	remote := &testResetRemote{}
	owner := openCollabTest(t, remote, invite, "發起人")
	owner.state.CreatorDevice, owner.state.Version = owner.device, collabID()
	if err := owner.save(); err != nil {
		t.Fatal(err)
	}
	localFile(t, owner, collabLocal+"/review/draft", "比對用的副本")
	localFile(t, owner, "index.html", "本機文件")
	credentials := map[string]string{}
	load := func(account string) (string, error) { return credentials[account], nil }
	store := func(account, code string) error {
		if account == collabAccount("project", invite.Project) {
			return errors.New("測試憑證儲存中斷")
		}
		credentials[account] = code
		return nil
	}
	if _, err := owner.resetCreator(ctx, load, store); err == nil || remote.removed != owner.state.Project {
		t.Fatalf("應保留中斷狀態並只移除目標專案：%s %v", remote.removed, err)
	}
	staged := credentials[collabAccount("reset", invite.Project)]
	replacement, err := decodeCollabInvite(staged)
	if err != nil || bytes.Equal(replacement.Key, invite.Key) {
		t.Fatal("重設必須產生新金鑰")
	}
	if _, err := owner.resetCreator(ctx, load, func(account, code string) error {
		credentials[account] = code
		return nil
	}); err != nil {
		t.Fatal(err)
	}
	state, err := readCollabState(owner.root)
	if err != nil || !state.NewProject || state.Version != "" || state.CreatorDevice != owner.device ||
		credentials[collabAccount("project", invite.Project)] != staged {
		t.Fatalf("應以同一組新金鑰完成重設並準備發布第一版：%+v %v", state, err)
	}
	if _, err := owner.root.Stat(collabResetFile); !errors.Is(err, fs.ErrNotExist) {
		t.Fatal("成功後應清除重設紀錄", err)
	}
	assertLocal(t, owner, "index.html", "本機文件")
}

func TestCollabGitHubResetOnlyDeletesProjectTree(t *testing.T) {
	project, other := collabID(), collabID()
	removed := false
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.Method + " " + r.URL.Path {
		case "GET /git/ref/heads/main":
			io.WriteString(w, `{"object":{"sha":"head"}}`)
		case "GET /git/commits/head":
			io.WriteString(w, `{"tree":{"sha":"base"}}`)
		case "GET /git/trees/base":
			io.WriteString(w, `{"tree":[{"path":"projects","type":"tree","sha":"projects-tree"},{"path":"README.md","type":"blob","sha":"readme"}]}`)
		case "GET /git/trees/projects-tree":
			entries := []map[string]string{{"path": other, "type": "tree", "sha": "other-tree"}}
			if !removed {
				entries = append(entries, map[string]string{"path": project, "type": "tree", "sha": "target-tree"})
			}
			json.NewEncoder(w).Encode(map[string]any{"tree": entries})
		case "POST /git/trees":
			var body struct {
				Base string `json:"base_tree"`
				Tree []map[string]any
			}
			json.NewDecoder(r.Body).Decode(&body)
			expected := map[string]any{"path": "projects/" + project, "mode": "040000", "type": "tree", "sha": nil}
			if removed || body.Base != "base" || !reflect.DeepEqual(body.Tree, []map[string]any{expected}) {
				t.Error("只應移除指定專案目錄", body)
			}
			io.WriteString(w, `{"sha":"new-tree"}`)
		case "POST /git/commits":
			io.WriteString(w, `{"sha":"next"}`)
		case "PATCH /git/refs/heads/main":
			var body map[string]any
			json.NewDecoder(r.Body).Decode(&body)
			if body["force"] != false || body["sha"] != "next" {
				t.Error("不得強制改寫 Git 歷史", body)
			}
			removed = true
		default:
			t.Error("意外的請求", r.Method, r.URL.Path)
			w.WriteHeader(404)
		}
	}))
	defer server.Close()
	g := collabGitHub{base: server.URL, branch: "main", http: server.Client()}
	for i := 0; i < 2; i++ {
		if err := g.removeProject(context.Background(), project); err != nil || !removed {
			t.Fatalf("移除應可重試：%v", err)
		}
	}
}

func TestVersionDocumentDownloadEmbedsImages(t *testing.T) {
	oldRoot, oldOrigin := root, origin
	root, origin = t.TempDir(), "http://127.0.0.1:4567"
	defer func() { root, origin = oldRoot, oldOrigin }()
	folder := filepath.Join(root, "export", "版本")
	for name, body := range map[string]string{
		"V1/修改設計.html": `<img src="../圖/0a1b.svg"><img src="../圖/ffff.svg">`,
		"圖/0a1b.svg":   "<svg/>",
	} {
		full := filepath.Join(folder, filepath.FromSlash(name))
		if err := os.MkdirAll(filepath.Dir(full), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(full, []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	get := func(query string) string {
		response := httptest.NewRecorder()
		handle(response, httptest.NewRequest(http.MethodGet, origin+"/export/%E7%89%88%E6%9C%AC/V1/%E4%BF%AE%E6%94%B9%E8%A8%AD%E8%A8%88.html"+query, nil))
		if response.Code != http.StatusOK {
			t.Fatalf("status %d: %s", response.Code, response.Body)
		}
		return response.Body.String()
	}
	if page := get(""); !strings.Contains(page, `src="../圖/0a1b.svg"`) {
		t.Fatalf("檢視時不該內嵌圖片：%s", page)
	}
	if page := get("?download=1"); !strings.Contains(page, `src="data:image/svg+xml;base64,PHN2Zy8+"`) || !strings.Contains(page, `src="../圖/ffff.svg"`) {
		t.Fatalf("下載檔的圖片不正確：%s", page)
	}
}
