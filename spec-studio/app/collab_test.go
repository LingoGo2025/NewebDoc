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
)

func TestCollabJoinPackageUsesOfficialSnapshotAndDownloadsChanges(t *testing.T) {
	ctx := context.Background()
	cloud, invite := newTestCollabCloud(), testInvite()
	owner := openCollabTest(t, cloud, invite, "發起人")
	seedCollabProject(t, owner)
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
		name, ok := strings.CutPrefix(entry.Name, "NWP3_SA/"+workDir+"/")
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
	if err != nil || result.Version != second.Version || result.Downloaded != 1 || result.Removed != 1 || result.Retained != 1 {
		t.Fatalf("差異同步結果 %+v，錯誤 %v", result, err)
	}
	if member.state.Author != "成員姓名" || len(cloud.reads) != 3 {
		t.Fatalf("預期只讀取兩次版本清單及一份檔案，讀取 %d 次", len(cloud.reads))
	}
	assertLocal(t, member, "畫面與流程文字規格.md", "後續正式規格")
	assertLocal(t, member, "網站地圖.md", "成員自己的草稿")
	if _, err := member.root.Stat("screens/A02.svg"); !errors.Is(err, fs.ErrNotExist) {
		t.Fatal("未更新的本機副本應套用線上刪除")
	}
}

func TestCollabExportSyncUploadsProposalThenDownloadsFormalChanges(t *testing.T) {
	ctx := context.Background()
	cloud, invite := newTestCollabCloud(), testInvite()
	owner := openCollabTest(t, cloud, invite, "整理者")
	member := openCollabTest(t, cloud, invite, "成員")
	seedCollabProject(t, owner)
	first := publishTest(t, owner)
	downloadTest(t, member, nil, nil)
	localFile(t, owner, "畫面與流程文字規格.md", "已發布的規格更新")
	second := publishTest(t, owner)
	localFile(t, member, "網站地圖.md", "成員的提案稿")
	if err := member.syncForExport(ctx); err != nil {
		t.Fatal(err)
	}
	assertLocal(t, member, "畫面與流程文字規格.md", "已發布的規格更新")
	assertLocal(t, member, "網站地圖.md", "成員的提案稿")
	head, _ := cloud.head(ctx)
	version, err := member.current(ctx, head)
	if err != nil || version.ID != second.Version || member.state.Version != second.Version {
		t.Fatalf("匯出同步應沿用最新版，不應把提案發布成新版：%v", err)
	}
	ids, err := member.inbox(ctx, head)
	if err != nil || len(ids) != 1 {
		t.Fatalf("應先上傳成員的提案：%v，%v", ids, err)
	}
	var submitted collabProposal
	if err := member.readJSON(ctx, head, "proposals/"+ids[0], &submitted); err != nil || submitted.Version != first.Version {
		t.Fatalf("提案應保留下載之前的基準版本：%v，%v", submitted.Version, err)
	}
}

func TestCollabSyncLogCombinesOperationsWithReviewableProposals(t *testing.T) {
	ctx := context.Background()
	cloud, invite := newTestCollabCloud(), testInvite()
	owner := openCollabTest(t, cloud, invite, "整理者")
	member := openCollabTest(t, cloud, invite, "成員")
	seedCollabProject(t, owner)
	first := publishTest(t, owner)
	downloadTest(t, member, nil, nil)
	localFile(t, member, "網站地圖.md", "成員的改稿")
	if count, err := member.uploadChanges(ctx); err != nil || count != 1 {
		t.Fatalf("上傳提案：%d，%v", count, err)
	}
	memberState, err := readCollabState(member.root)
	if err != nil || len(memberState.Activity) != 3 {
		t.Fatalf("應保留發布、下載和上傳紀錄：%+v，%v", memberState.Activity, err)
	}
	if memberState.Activity[0].Kind != "publish" || memberState.Activity[0].Version != first.Version ||
		memberState.Activity[1].Kind != "download" || memberState.Activity[2].Kind != "upload" {
		t.Fatal(memberState.Activity)
	}
	result, err := owner.refreshSyncLog(ctx)
	if err != nil {
		t.Fatal(err)
	}
	log := result.(map[string]any)
	activity := log["activity"].([]collabActivity)
	if len(activity) != 1 || activity[0].Kind != "publish" || activity[0].Count == -1 {
		t.Fatal("更新紀錄不應重複新增正式版或替換摘要", activity)
	}
	proposals := log["proposals"].([]collabProposal)
	if len(proposals) != 1 || proposals[0].ID != memberState.Activity[2].ID {
		t.Fatal("應可從同步紀錄取得已上傳的提案", proposals)
	}
	text, err := owner.previewProposal(proposals[0].ID, "網站地圖.md", "after")
	if err != nil || text != "成員的改稿" {
		t.Fatalf("預覽提案：%q，%v", text, err)
	}
	if _, err := owner.prepareRound([]string{proposals[0].ID}); err != nil {
		t.Fatal(err)
	}
	result, err = owner.syncLog()
	if err != nil || len(result.(map[string]any)["round"].(collabRound).Proposals) != 1 {
		t.Fatal("同步紀錄應能辨識本輪已交辦的提案", err)
	}
	member.state.Version = "unsaved"
	member.logTransferFailure(collabRequest{Action: "download-safe"}, errors.New("測試連線中斷"))
	disk, err := readCollabState(member.root)
	if err != nil || disk.Version != first.Version || disk.Activity[len(disk.Activity)-1].Error != "測試連線中斷" {
		t.Fatalf("失敗紀錄應保留已提交的狀態：%+v，%v", disk, err)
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
		Project: invite.Project, Repo: invite.Repo, Author: author, Base: map[string]collabFile{}, Sent: map[string]string{},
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

func downloadTest(t *testing.T, s *collabSession, use, keep []string) collabPlan {
	t.Helper()
	plan, err := s.download(context.Background(), "", nil, nil)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := s.download(context.Background(), plan.Stamp, use, keep); err != nil {
		t.Fatal(err)
	}
	return plan
}

func uploadTest(t *testing.T, s *collabSession, names ...string) collabProposal {
	t.Helper()
	plan, err := s.proposalPlan()
	if err != nil {
		t.Fatal(err)
	}
	p, err := s.uploadProposal(context.Background(), plan.Stamp, "內部提案", names)
	if err != nil {
		t.Fatal(err)
	}
	return p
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
	downloadTest(t, member, nil, nil)
	for _, read := range cloud.reads {
		if strings.Contains(read, "/objects/") {
			t.Fatal("相同檔案被重新下載")
		}
	}
	assertLocal(t, member, "畫面與流程文字規格.md", "甲的本機草稿")
	if !bytes.Contains(mustLocal(t, member, "project.json"), []byte("MACHINE_PATH")) {
		t.Fatal("本機設定遺失")
	}
	downloadTest(t, fresh, nil, nil)
	if _, err := fresh.root.Stat(collabDraft); !errors.Is(err, fs.ErrNotExist) {
		t.Fatal("初版包含本機草稿")
	}
	localFile(t, fresh, collabDraft, `window.FILL_PENDING={"notes":{"A02":{"before":[],"notes":["乙的意見"]}}};`)
	localFile(t, member, collabDraft, `window.FILL_PENDING={"notes":{"A02":{"before":[],"notes":["甲的意見"]}}};`)

	p1 := uploadTest(t, member, "畫面與流程文字規格.md", collabDraft)
	p2 := uploadTest(t, fresh, collabDraft)
	if p1.ID == p2.ID || p1.Author == p2.Author {
		t.Fatal("提案無法辨識來源")
	}
	prior := owner.state.Version
	received, err := owner.downloadProposals(ctx)
	if err != nil || len(received) != 2 {
		t.Fatalf("收到提案：%d %v", len(received), err)
	}
	round, err := owner.prepareRound([]string{p1.ID, p2.ID})
	if err != nil || !strings.Contains(round, "交辦說明.md") {
		t.Fatalf("交辦輪次：%v %v", round, err)
	}
	assertLocal(t, owner, "畫面與流程文字規格.md", "共有規格")

	// A later submission stays outside the frozen round.
	localFile(t, fresh, collabDraft, `window.FILL_PENDING={"notes":{"A02":{"before":[],"notes":["下一輪"]}}};`)
	p3 := uploadTest(t, fresh, collabDraft)
	localFile(t, owner, "畫面與流程文字規格.md", "AI 審閱後的正式版")
	localFile(t, owner, collabRounds+"/"+owner.state.Prepared+"/處理結果.json",
		`[{"proposal":"`+p1.ID+`","status":"部分採用","result":"確認欄位"},{"proposal":"`+p2.ID+`","status":"待確認","result":"跨頁規則待確認"}]`)
	published := publishTest(t, owner)
	if published.Version == prior {
		t.Fatal("正式版未變更")
	}
	head, _ = cloud.head(ctx)
	next, err := owner.current(ctx, head)
	if err != nil || !reflect.DeepEqual(next.Proposals, []string{p1.ID, p2.ID}) || next.Handled[p3.ID].Status != "" {
		t.Fatalf("發布範圍錯誤：%+v %v", next.Proposals, err)
	}
	cloud.reads = nil
	downloadTest(t, fresh, nil, nil)
	if len(cloud.reads) != 3 {
		t.Fatalf("只需讀取兩次清單與已更新檔案：%v", cloud.reads)
	}
	assertLocal(t, fresh, "畫面與流程文字規格.md", "AI 審閱後的正式版")
	assertLocal(t, fresh, collabDraft, `window.FILL_PENDING={"notes":{"A02":{"before":[],"notes":["下一輪"]}}};`)
	downloadTest(t, member, nil, nil)
	assertLocal(t, member, "畫面與流程文字規格.md", "甲的本機草稿")
	downloadTest(t, member, []string{"畫面與流程文字規格.md"}, nil)
	assertLocal(t, member, "畫面與流程文字規格.md", "AI 審閱後的正式版")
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
	downloadTest(t, b, nil, nil)
	localFile(t, b, "網站地圖.md", "乙的提案")
	preview, err := b.proposalPlan()
	if err != nil {
		t.Fatal(err)
	}
	cloud.fail = true
	first, err := b.uploadProposal(ctx, preview.Stamp, "", []string{"網站地圖.md"})
	if err == nil || first.ID == "" {
		t.Fatal("應保留待上傳批次")
	}
	cloud.fail = false
	cloud.lostResponse = true
	if _, err := b.uploadProposal(ctx, "", "", nil); err == nil {
		t.Fatal("模擬回覆遺失未觸發")
	}
	cloud.lostResponse = false
	retry, err := b.uploadProposal(ctx, "", "", nil)
	head, _ := cloud.head(ctx)
	ids, _ := a.inbox(ctx, head)
	if err != nil || retry.ID != first.ID || !reflect.DeepEqual(ids, []string{first.ID}) {
		t.Fatalf("重試重複或遺失：%v %v", ids, err)
	}

	localFile(t, a, "網站地圖.md", "甲要發布")
	oldPlan, err := a.publish(ctx, "", "")
	if err != nil {
		t.Fatal(err)
	}
	publishTest(t, b)
	if _, err := a.publish(ctx, oldPlan.Stamp, ""); err == nil {
		t.Fatal("覆寫較新的線上正式版")
	}
	assertLocal(t, a, "網站地圖.md", "甲要發布")
	downloadTest(t, a, nil, nil)
	assertLocal(t, a, "網站地圖.md", "甲要發布")
}

func TestCollabInstallRollbackAndLocalDeletion(t *testing.T) {
	cloud := newTestCollabCloud()
	s := openCollabTest(t, cloud, testInvite(), "甲")
	localFile(t, s, "index.html", "舊版")
	localFile(t, s, "網站地圖.md", "本機")
	local, err := collabInventory(s.root, false, false)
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

func TestCollabKeyRotationKeepsActiveProjectAndProposals(t *testing.T) {
	ctx := context.Background()
	cloud := newTestCollabCloud()
	invite := testInvite()
	owner := openCollabTest(t, cloud, invite, "整理者")
	member := openCollabTest(t, cloud, invite, "甲")
	seedCollabProject(t, owner)
	publishTest(t, owner)
	downloadTest(t, member, nil, nil)
	localFile(t, member, "網站地圖.md", "金鑰更換前提出")
	proposal := uploadTest(t, member, "網站地圖.md")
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
	downloadTest(t, fresh, nil, nil)
	assertLocal(t, fresh, "網站地圖.md", "共有地圖")
	items, err := fresh.downloadProposals(ctx)
	if err != nil || len(items) != 1 || items[0].ID != proposal.ID {
		t.Fatalf("新金鑰未保留提案：%+v %v", items, err)
	}
	assertLocal(t, fresh, collabLocal+"/proposals/"+proposal.ID+"/after/網站地圖.md", "金鑰更換前提出")
	member.invite = next
	downloadTest(t, member, nil, nil)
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
