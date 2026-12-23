package main

import (
	"context"
	"encoding/json"
	"errors"
	"io/fs"
	"slices"
	"strings"
	"testing"
)

const mergeSpec = "畫面與流程文字規格.md"

const mergeBase = "# 規格\n\n## 頁面\n\n### A01｜首頁\n\n- 按鈕：藍色\n- 標題：歡迎\n\n### A02｜清單\n\n- 每頁 10 筆\n\n## 決策清單\n\n| 編號 | 事項 |\n|---|---|\n| D-001 | 登入方式 |\n\n## 更新紀錄\n\n- 2026-01-01 初版\n"

func mergeText(name, base, here, there string, picks map[string]string) (string, []mergeChunk) {
	work := &merger{name: name, choices: picks, used: map[string]bool{}}
	data, err := work.file([]byte(base), []byte(here), []byte(there))
	if err != nil {
		return "ERR " + err.Error(), nil
	}
	return string(data), work.chunks
}

func TestMergeTextCombinesSeparateEdits(t *testing.T) {
	here := strings.Replace(mergeBase, "按鈕：藍色", "按鈕：紅色", 1)
	there := strings.Replace(mergeBase, "每頁 10 筆", "每頁 20 筆", 1)
	got, chunks := mergeText(mergeSpec, mergeBase, here, there, nil)
	want := strings.Replace(here, "每頁 10 筆", "每頁 20 筆", 1)
	if got != want || len(chunks) != 0 {
		t.Fatalf("不同頁面應自動合併：%v\n%s", chunks, got)
	}
	// 相鄰兩行各改一行，也不需要使用者判斷。
	there = strings.Replace(mergeBase, "標題：歡迎", "標題：您好", 1)
	if got, chunks = mergeText(mergeSpec, mergeBase, here, there, nil); len(chunks) != 0 ||
		!strings.Contains(got, "- 按鈕：紅色\n- 標題：您好\n") {
		t.Fatalf("相鄰的修改應各自保留：%v\n%s", chunks, got)
	}
	// 同一位置各加一筆：兩筆都保留，線上的在前。
	add := func(line string) string {
		return strings.Replace(mergeBase, "- 2026-01-01 初版\n", "- 2026-01-01 初版\n"+line+"\n", 1)
	}
	if got, chunks = mergeText(mergeSpec, mergeBase, add("- 甲"), add("- 乙"), nil); len(chunks) != 0 || !strings.HasSuffix(got, "初版\n- 乙\n- 甲\n") {
		t.Fatalf("同一位置的新增應都保留：%v\n%s", chunks, got)
	}
	if got, chunks = mergeText(mergeSpec, mergeBase, mergeBase, there, nil); got != there || len(chunks) != 0 {
		t.Fatal("本機沒改時應採用線上內容")
	}
}

func TestMergeTextAsksOnlyForTheSameParagraph(t *testing.T) {
	here := strings.Replace(strings.Replace(mergeBase, "藍色", "紅色", 1), "10 筆", "50 筆", 1)
	there := strings.Replace(mergeBase, "藍色", "綠色", 1)
	_, chunks := mergeText(mergeSpec, mergeBase, here, there, nil)
	if len(chunks) != 1 || chunks[0].Label != "A01｜首頁" || chunks[0].Here != "- 按鈕：紅色" || chunks[0].There != "- 按鈕：綠色" || !chunks[0].Both {
		t.Fatalf("只需要確認同一段：%+v", chunks)
	}
	for use, line := range map[string]string{"local": "- 按鈕：紅色\n", "cloud": "- 按鈕：綠色\n", "both": "- 按鈕：綠色\n- 按鈕：紅色\n"} {
		got, rest := mergeText(mergeSpec, mergeBase, here, there, map[string]string{chunks[0].ID: use})
		if len(rest) != 0 || !strings.Contains(got, line+"- 標題：歡迎") || !strings.Contains(got, "50 筆") {
			t.Fatalf("%s：%v\n%s", use, rest, got)
		}
	}
	// 兩邊都新增同一個頁面編號，不能兩份都留。
	page := func(title string) string {
		return strings.Replace(mergeBase, "## 決策清單", "### A03｜"+title+"\n\n內容\n\n## 決策清單", 1)
	}
	if _, chunks := mergeText(mergeSpec, mergeBase, page("訂單"), page("會員"), nil); len(chunks) != 1 {
		t.Fatalf("重複的頁面編號應由使用者確認：%+v", chunks)
	}
	// 一邊刪除整段、另一邊修改。
	gone := strings.Replace(mergeBase, "- 按鈕：藍色\n- 標題：歡迎\n", "", 1)
	if _, chunks := mergeText(mergeSpec, mergeBase, gone, there, nil); len(chunks) != 1 || chunks[0].Both {
		t.Fatalf("刪除與修改衝突應由使用者確認：%+v", chunks)
	}
}

func TestMergeJSONByFieldAndID(t *testing.T) {
	base := "{\n \"updated\": \"1\",\n \"items\": [\n  {\"id\": \"C-001\", \"status\": \"open\", \"note\": \"\"}\n ]\n}\n"
	here := `{"updated":"2","items":[{"id":"C-001","status":"closed","note":""},{"id":"C-002","status":"open"}]}`
	there := "{\n \"updated\": \"3\",\n \"items\": [\n  {\"id\": \"C-001\", \"status\": \"open\", \"note\": \"看過 <b>\"}\n ]\n}\n"
	got, chunks := mergeText("衝突檢查.json", base, here, there, nil)
	var data struct {
		Updated string
		Items   []struct{ ID, Status, Note string }
	}
	if err := json.Unmarshal([]byte(got), &data); err != nil || len(chunks) != 0 || data.Updated != "3" || len(data.Items) != 2 ||
		data.Items[0].Status != "closed" || data.Items[0].Note != "看過 <b>" || !strings.Contains(got, "看過 <b>") || !strings.HasPrefix(got, "{\n \"updated\"") {
		t.Fatalf("%v %v\n%s", err, chunks, got)
	}
	if _, chunks := mergeText("project.json", `{"name":"甲","areas":["A"]}`, `{"name":"乙","areas":["A"]}`, `{"name":"丙","areas":["A"]}`, nil); len(chunks) != 1 || chunks[0].Label != "name" || chunks[0].Here != "乙" {
		t.Fatalf("同一欄位不同值應確認：%+v", chunks)
	}
	bundle := func(a, b string) string {
		return "// 產生檔\nwindow.SVG_SOURCES={\"screens/A01.svg\":\"" + a + "\",\"screens/A02.svg\":\"" + b + "\"};\n"
	}
	if got, chunks := mergeText("assets/svg_sources.js", bundle("1", `<\/a>`), bundle("甲", `<\/a>`), bundle("1", "乙"), nil); got != bundle("甲", "乙") || len(chunks) != 0 {
		t.Fatalf("打包檔應逐張合併：%v %s", chunks, got)
	}
	if got, _ := mergeText("assets/svg_sources.js", bundle("1", `<\/a>`), bundle("甲", `<\/a>`), bundle("乙", `<\/a>`), nil); got != bundle("乙", `<\/a>`) {
		t.Fatalf("打包檔衝突不詢問使用者：%s", got)
	}
}

func TestMergeLinesMatchesLongFiles(t *testing.T) {
	base := make([]string, 6000)
	for i := range base {
		base[i] = strings.Repeat("重複", i%7)
	}
	here, there := slices.Clone(base), slices.Clone(base)
	here[10], there[5990] = "甲", "乙"
	got, chunks := mergeText("x.md", strings.Join(base, "\n"), strings.Join(here, "\n"), strings.Join(there, "\n"), nil)
	base[10], base[5990] = "甲", "乙"
	if got != strings.Join(base, "\n") || len(chunks) != 0 {
		t.Fatalf("長檔合併錯誤：%d 個衝突", len(chunks))
	}
}

func roundFile(ids ...string) string {
	rows := []string{}
	for _, id := range ids {
		rows = append(rows, `{"id":"`+id+`","title":"`+id+`","started":"1","closed":"2","entries":[]}`)
	}
	return `{"rounds":[` + strings.Join(rows, ",") + `]}`
}

func mergeTeam(t *testing.T) (*testCollabCloud, *collabSession, *collabSession, *collabSession) {
	t.Helper()
	cloud, invite := newTestCollabCloud(), testInvite()
	a, b, c := openCollabTest(t, cloud, invite, "甲"), openCollabTest(t, cloud, invite, "乙"), openCollabTest(t, cloud, invite, "丙")
	a.state.NewProject = true
	localFile(t, a, "index.html", "<html>首頁</html>")
	localFile(t, a, "project.json", `{"name":"P","engine_version":"0.80.0","kit":{"path":"/x"}}`)
	localFile(t, a, mergeSpec, mergeBase)
	localFile(t, a, "AI處理紀錄.json", roundFile("AI-0001"))
	localFile(t, a, "衝突檢查.json", `{"items":[{"id":"C-001","key":"k1"}]}`)
	localFile(t, a, "assets/dev_notes.js", `window.DEV_NOTES={"A01":{"designer":[]},"A02":{"designer":["既有說明"]}};`)
	for _, s := range []*collabSession{a, b, c} {
		syncTest(t, s)
	}
	return cloud, a, b, c
}

func TestSyncEveryonesAIEditsMergeAndRenumber(t *testing.T) {
	_, a, b, c := mergeTeam(t)
	edit := func(s *collabSession, from, to, decision string) {
		text := strings.Replace(mergeBase, from, to, 1)
		text = strings.Replace(text, "| D-001 | 登入方式 |\n", "| D-001 | 登入方式 |\n| D-002 | "+decision+" |\n", 1)
		localFile(t, s, mergeSpec, text+"- 依 AI-0002 處理，見 D-002\n")
		localFile(t, s, "AI處理紀錄.json", strings.Replace(roundFile("AI-0001", "AI-0002"), `"title":"AI-0002"`, `"title":"`+decision+`"`, 1))
		localFile(t, s, "衝突檢查.json", `{"items":[{"id":"C-001","key":"k1"},{"id":"C-002","key":"`+decision+`"}]}`)
	}
	edit(a, "藍色", "紅色", "甲的決策")
	edit(b, "10 筆", "20 筆", "乙的決策")
	if result := syncTest(t, a); result.Published == "" {
		t.Fatal("甲的修改應直接成為最新版")
	}
	if result := syncTest(t, b); result.Published == "" || result.Download.Merged != 3 {
		t.Fatalf("乙應自動合併並送出：%+v", result)
	}
	syncTest(t, a)
	syncTest(t, c)
	for _, s := range []*collabSession{a, b, c} {
		text := string(mustLocal(t, s, mergeSpec))
		for _, want := range []string{"紅色", "20 筆", "| D-002 | 甲的決策 |\n| D-003 | 乙的決策 |", "- 依 AI-0002 處理，見 D-002\n- 依 AI-0003 處理，見 D-003"} {
			if !strings.Contains(text, want) {
				t.Fatalf("%s 缺少 %q：\n%s", s.state.Author, want, text)
			}
		}
		rounds, err := recordFamilies[0].read(mustLocal(t, s, "AI處理紀錄.json"))
		if err != nil || len(rounds) != 3 {
			t.Fatalf("處理輪次應連號：%v %v", rounds, err)
		}
		checks, _ := recordFamilies[2].read(mustLocal(t, s, "衝突檢查.json"))
		if checks[2] != "甲的決策" || checks[3] != "乙的決策" {
			t.Fatalf("衝突編號應接續：%v", checks)
		}
	}
}

func TestSyncRegeneratesBundlesFromCombinedSources(t *testing.T) {
	if projectPython() == "" {
		t.Skip("沒有 Python")
	}
	_, a, b, _ := mergeTeam(t)
	script := "import pathlib\nout = ';'.join(p.name + p.read_text(encoding='utf-8') for p in sorted(pathlib.Path('screens').glob('*.svg')))\npathlib.Path('assets/svg_sources.js').write_text('window.SVG_SOURCES={\"all\":\"' + out + '\"};\\n', encoding='utf-8')\n"
	draw := func(s *collabSession, page, text string) {
		localFile(t, s, "scripts/sync.py", script)
		localFile(t, s, "screens/"+page+".svg", text)
		if warning := regenerateProject(context.Background(), s.root.Name()); warning != "" {
			t.Fatal(warning)
		}
	}
	bundle := func(s *collabSession, want string) {
		t.Helper()
		assertLocal(t, s, "assets/svg_sources.js", `window.SVG_SOURCES={"all":"`+want+`"};`+"\n")
	}
	draw(a, "A01", "甲")
	draw(b, "A01", "乙")
	syncTest(t, a)
	result := b.sync(context.Background(), nil, nil, true)
	if len(result.Download.Conflicts) != 1 {
		t.Fatalf("只需要確認圖稿：%+v", result.Download.Conflicts)
	}
	conflict := result.Download.Conflicts[0]
	if result = b.sync(context.Background(), []mergeChoice{{conflict.Path, conflict.Chunks[0].ID, "cloud"}}, nil, true); result.Stopped != "" {
		t.Fatal(result.Stopped)
	}
	bundle(b, "A01.svg甲")
	draw(a, "A02", "二")
	draw(b, "A03", "三")
	syncTest(t, a)
	syncTest(t, b)
	syncTest(t, a)
	for _, s := range []*collabSession{a, b} {
		bundle(s, "A01.svg甲;A02.svg二;A03.svg三")
	}
}

func TestSyncFilesCreatedOnBothSides(t *testing.T) {
	_, a, b, _ := mergeTeam(t)
	const extra, removals = "設計者補充.md", "設計者補充刪除紀錄.json"
	localFile(t, a, extra, "# 設計者補充\n\n### 全站\n\n- 甲的補充\n")
	localFile(t, b, extra, "# 設計者補充\n\n### 全站\n\n- 乙的補充\n")
	localFile(t, a, removals, `[{"id":"DEL-001","target":"A01","text":"甲刪"}]`)
	localFile(t, b, removals, `[{"id":"DEL-001","target":"A02","text":"乙刪"}]`)
	syncTest(t, a)
	syncTest(t, b)
	syncTest(t, a)
	for _, s := range []*collabSession{a, b} {
		assertLocal(t, s, extra, "# 設計者補充\n\n### 全站\n\n- 甲的補充\n- 乙的補充\n")
		var rows []struct{ ID, Text string }
		if err := json.Unmarshal(mustLocal(t, s, removals), &rows); err != nil || len(rows) != 2 || rows[1].ID != "DEL-002" || rows[1].Text != "乙刪" {
			t.Fatalf("兩邊的紀錄都要保留並接續編號：%+v %v", rows, err)
		}
	}
	// 沒有共同版本的既有資料夾加入時，不猜測，重複比對也一樣。
	other := openCollabTest(t, a.remote, a.invite, "外來副本")
	localFile(t, other, extra, "另一份內容")
	localFile(t, other, "assets/dev_notes.js", "window.DEV_NOTES={};")
	for range 2 {
		if pulled := downloadTest(t, other); len(pulled.Conflicts) != 1 || pulled.Conflicts[0].Kind != "file" {
			t.Fatalf("應整份選擇：%+v", pulled.Conflicts)
		}
	}
	assertLocal(t, other, extra, "另一份內容")
}

func TestSyncProcessedNotesCloseForEveryone(t *testing.T) {
	cloud, a, b, c := mergeTeam(t)
	draft := func(s *collabSession, body string) { localFile(t, s, collabDraft, "window.FILL_PENDING="+body+";\n") }
	pending := func(s *collabSession) string {
		var all []string
		notes, _, err := readItemDraft(s.root)
		if err != nil {
			t.Fatal(err)
		}
		for page, row := range notes.Notes {
			if len(row.FromIndex) != len(row.Notes) || len(row.From) != len(row.Notes) {
				t.Fatalf("%s 欄位長度不一致：%+v", page, row)
			}
			for i, note := range row.Notes {
				if from := row.From[i]; from == nil || *from != note {
					all = append(all, page+note)
				}
			}
		}
		slices.Sort(all)
		return strings.Join(all, "、")
	}
	// 乙新增兩條並修改一條既有補充；丙收到後改了其中一條。
	draft(b, `{"notes":{"A01":{"before":[],"notes":["按鈕改大","加說明"],"from":[null,null],"fromIndex":[null,null]},"A02":{"before":["既有說明"],"notes":["既有說明（更新）"],"from":["既有說明"],"fromIndex":[0]}}}`)
	for _, s := range []*collabSession{b, a, c} {
		syncTest(t, s)
	}
	if got := pending(a); got != "A01加說明、A01按鈕改大、A02既有說明（更新）" {
		t.Fatalf("甲應看到乙的補充，修改要對到原本那條：%s", got)
	}
	if row := itemTestDraft(t, a).Notes["A02"]; len(row.Notes) != 1 || row.Before[0] != "既有說明" {
		t.Fatalf("修改既有補充不應變成多一條：%+v", row)
	}
	edited := itemTestDraft(t, c)
	edited.Notes["A01"].Notes[1] = "加說明與連結"
	itemTestSaveDraft(t, c, edited)
	localFile(t, a, "assets/dev_notes.js", `window.DEV_NOTES={"A01":{"designer":["按鈕改大","加說明"]},"A02":{"designer":["既有說明（更新）"]}};`)
	// 甲的 AI 還沒收尾：不送出專案內容，也不結案。
	localFile(t, a, "AI處理紀錄.json", `{"rounds":[{"id":"AI-0001","closed":"2"},{"id":"AI-0002","started":"3"}]}`)
	draft(a, `{"notes":{}}`)
	if result := a.sync(context.Background(), nil, nil, true); !strings.Contains(result.Stopped, "AI-0002") || result.Published != "" || result.UploadedItems != 0 {
		t.Fatalf("處理到一半不應送出：%+v", result)
	}
	localFile(t, a, "AI處理紀錄.json", roundFile("AI-0001", "AI-0002"))
	if result := syncTest(t, a); result.Published == "" || result.UploadedItems != 3 {
		t.Fatalf("AI 處理完的補充應一併結案：%+v", result)
	}
	if result := syncTest(t, b); result.Items.Settled != 3 || pending(b) != "" {
		t.Fatalf("提出者不應再看到待處理：%+v %s", result, pending(b))
	}
	if result := syncTest(t, c); pending(c) != "A01加說明與連結" || result.UploadedItems != 1 {
		t.Fatalf("丙另外改過的補充應保留為對該條的修改：%+v %s", result, pending(c))
	}
	if row := itemTestDraft(t, c).Notes["A01"]; !slices.Equal(row.Before, []string{"按鈕改大", "加說明"}) || len(row.Notes) != 2 {
		t.Fatalf("應以規格目前內容為起點：%+v", row)
	}
	syncTest(t, b)
	if pending(b) != "A01加說明與連結" || len(itemTestDraft(t, b).Notes["A01"].Notes) != 2 {
		t.Fatalf("乙應看到丙的修改：%+v", itemTestDraft(t, b).Notes["A01"])
	}
	fresh := openCollabTest(t, cloud, a.invite, "丁")
	syncTest(t, fresh)
	if pending(fresh) != "A01加說明與連結" {
		t.Fatalf("新成員不應看到已處理的補充：%s", pending(fresh))
	}
}

func TestSyncDoesNotRepeatNotesAlreadyInSpec(t *testing.T) {
	_, a, b, c := mergeTeam(t)
	// 舊版 App 併入補充後沒有結案，線上仍列為待處理。
	localFile(t, b, collabDraft, `window.FILL_PENDING={"notes":{"A01":{"before":[],"notes":["按鈕改大"],"fromIndex":[null]}}};`)
	syncTest(t, b)
	localFile(t, a, "assets/dev_notes.js", `window.DEV_NOTES={"A01":{"designer":["按鈕改大"]},"A02":{"designer":["既有說明"]}};`)
	publishTest(t, a)
	syncTest(t, c)
	if _, exists := itemTestDraft(t, c).Notes["A01"]; exists {
		t.Fatal("規格已有的補充不應再列為待處理")
	}
	syncTest(t, b)
	if _, exists := itemTestDraft(t, b).Notes["A01"]; exists {
		t.Fatal("提出者也應一併結案")
	}
}

// 0.80 以前的 App 會把個人顯示設定放進線上版本；新版要能接手，也不能因此刪掉任何人本機的設定。
func TestSyncContinuesProjectsFromOlderApps(t *testing.T) {
	ctx := context.Background()
	cloud, a, b, _ := mergeTeam(t)
	names := []string{"assets/fill_home_visibility.json", "assets/fill_manual_marks.json", "assets/fill_viewer_layout.json"}
	head, _ := cloud.head(ctx)
	var version collabVersion
	if err := a.readJSON(ctx, head, collabCurrent, &version); err != nil {
		t.Fatal(err)
	}
	writes := map[string]func() ([]byte, error){}
	for _, name := range names {
		entry := collabFile{Object: collabID(), Hash: collabHash([]byte("舊版共用")), Size: len("舊版共用")}
		version.Files[name] = entry
		a.put(writes, a.invite.objectPath(entry.Object), func() ([]byte, error) { return []byte("舊版共用"), nil })
		for _, s := range []*collabSession{a, b} {
			s.state.Base[name] = entry
			localFile(t, s, name, "本機設定")
		}
	}
	a.putJSON(writes, collabCurrent, version)
	if err := cloud.commit(ctx, head, writes); err != nil {
		t.Fatal(err)
	}
	for _, s := range []*collabSession{a, b} { // 換成新版 App 後重新開啟專案
		if err := s.save(); err != nil {
			t.Fatal(err)
		}
		state, err := readCollabState(s.root)
		if err != nil {
			t.Fatal(err)
		}
		s.state = state
	}
	localFile(t, a, mergeSpec, strings.Replace(mergeBase, "藍色", "紅色", 1))
	if result := syncTest(t, a); result.Uploaded != 1 {
		t.Fatalf("只應送出規格：%+v", result)
	}
	if result := syncTest(t, b); result.Download.Count != 1 || result.Uploaded != 0 {
		t.Fatalf("只應取得規格：%+v", result)
	}
	for _, s := range []*collabSession{a, b} {
		for _, name := range names {
			assertLocal(t, s, name, "本機設定")
		}
	}
}

func TestSyncKeepsPersonalSettingsAndChecksToolVersion(t *testing.T) {
	_, a, b, _ := mergeTeam(t)
	localFile(t, a, "assets/fill_home_visibility.json", `{"theme":"dark"}`)
	localFile(t, a, "project.json", `{"name":"P","engine_version":"0.81.0","kit":{"path":"/x"}}`)
	localFile(t, a, "index.html", "<html>新版工具</html>")
	syncTest(t, a)
	localFile(t, b, collabDraft, `window.FILL_PENDING={"notes":{"A01":{"before":[],"notes":["新補充"],"fromIndex":[null]}}};`)
	result := b.sync(context.Background(), nil, nil, true)
	if !strings.Contains(result.Stopped, "0.81.0") || result.UploadedItems != 1 {
		t.Fatalf("工具較舊時只同步補充：%+v", result)
	}
	assertLocal(t, b, "index.html", "<html>首頁</html>")
	localFile(t, b, "project.json", `{"name":"P","engine_version":"0.81.0","kit":{"path":"/y"}}`)
	syncTest(t, b)
	assertLocal(t, b, "index.html", "<html>新版工具</html>")
	if _, err := b.root.Stat("assets/fill_home_visibility.json"); !errors.Is(err, fs.ErrNotExist) {
		t.Fatal("個人顯示設定不應同步")
	}
	if !newerVersion("0.10.0", "0.9.9") || newerVersion("0.80.2", "0.80.2") || newerVersion("0.80", "0.80.1") {
		t.Fatal("版本比較錯誤")
	}
}

// busyRemote 在送出前先讓另一位成員完成同步，模擬兩人同時按下按鈕。
type busyRemote struct {
	collabRemote
	first func()
}

func (r *busyRemote) commit(ctx context.Context, parent string, writes map[string]func() ([]byte, error)) error {
	if run := r.first; run != nil {
		r.first = nil
		run()
	}
	return r.collabRemote.commit(ctx, parent, writes)
}

func TestSyncTwoMembersAtTheSameTime(t *testing.T) {
	cloud, a, b, c := mergeTeam(t)
	localFile(t, a, mergeSpec, strings.Replace(mergeBase, "藍色", "紅色", 1))
	localFile(t, b, mergeSpec, strings.Replace(mergeBase, "10 筆", "20 筆", 1))
	b.remote = &busyRemote{cloud, func() { syncTest(t, a) }}
	result := syncTest(t, b)
	if result.Published == "" || result.Download.Merged != 1 {
		t.Fatalf("應重新合併後送出，不需要使用者重按：%+v", result)
	}
	// 對方只送補充時，不必重新合併，也不能讓這次同步失敗。
	localFile(t, a, collabDraft, `window.FILL_PENDING={"notes":{"A01":{"before":[],"notes":["同時提出"],"fromIndex":[null]}}};`)
	localFile(t, b, "flows/order.puml", "流程")
	b.remote = &busyRemote{cloud, func() {
		if n, err := a.uploadItems(context.Background(), false); n != 1 || err != nil {
			t.Fatal(n, err)
		}
	}}
	if result = syncTest(t, b); result.Published == "" {
		t.Fatalf("應直接送出：%+v", result)
	}
	syncTest(t, c)
	text := string(mustLocal(t, c, mergeSpec))
	if !strings.Contains(text, "紅色") || !strings.Contains(text, "20 筆") || itemTestDraft(t, c).Notes["A01"].Notes[0] != "同時提出" {
		t.Fatalf("兩邊的內容都要在：\n%s", text)
	}
}

func TestSyncDeleteAgainstEditAsksOnce(t *testing.T) {
	ctx := context.Background()
	_, a, b, _ := mergeTeam(t)
	localFile(t, a, "flows/order.puml", "甲")
	syncTest(t, a)
	syncTest(t, b)
	if err := b.root.Remove("flows/order.puml"); err != nil {
		t.Fatal(err)
	}
	localFile(t, a, "flows/order.puml", "甲改")
	syncTest(t, a)
	result := b.sync(ctx, nil, nil, true)
	if len(result.Download.Conflicts) != 1 || result.Download.Conflicts[0].Kind != "deleted-here" || result.Published != "" {
		t.Fatalf("刪除與修改應確認：%+v", result)
	}
	conflict := result.Download.Conflicts[0]
	if result = b.sync(ctx, []mergeChoice{{conflict.Path, conflict.Chunks[0].ID, "local"}}, nil, true); result.Stopped != "" || result.Published == "" {
		t.Fatalf("確認刪除後應送出：%+v", result)
	}
	syncTest(t, a)
	if _, err := a.root.Stat("flows/order.puml"); !errors.Is(err, fs.ErrNotExist) {
		t.Fatal("確認的刪除應同步給其他人")
	}
}
