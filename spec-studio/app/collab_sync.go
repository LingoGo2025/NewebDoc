package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"maps"
	"os"
	"os/exec"
	"path"
	"path/filepath"
	"runtime"
	"slices"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

// 「同步」是協作唯一的動作：取得其他人的內容、併進本機、把本機完成的內容提供給所有人。
// 每位成員都能讓 AI 修改後直接同步，沒有另外的審閱或發布步驟。

type collabTransfer struct {
	Stage string `json:"stage"`
	Done  int    `json:"done"`
	Total int    `json:"total"`
}

type collabTransferKey struct{}

var currentCollabTransfer atomic.Pointer[collabTransfer]

func trackCollabTransfer(ctx context.Context) context.Context {
	currentCollabTransfer.Store(&collabTransfer{Stage: "準備中"})
	return context.WithValue(ctx, collabTransferKey{}, true)
}

func reportCollabTransfer(ctx context.Context, stage string, done, total int) {
	if ctx.Value(collabTransferKey{}) == true {
		currentCollabTransfer.Store(&collabTransfer{Stage: stage, Done: done, Total: total})
	}
}

// 其他成員在這段期間也完成了同步，重新合併後再送出。
var errCollabStale = errors.New("其他成員剛完成同步，請再同步一次")

type collabToolsError struct{ cloud, here string }

func (e collabToolsError) Error() string {
	return fmt.Sprintf("這個專案已由 %s 版工具更新，這台電腦的專案工具是 %s。請先請 AI「更新工具組並升級這個專案」，再同步一次", e.cloud, e.here)
}

type pullSummary struct {
	Version   string         `json:"version"`
	Count     int            `json:"count"`
	Merged    int            `json:"merged"`
	Conflicts []fileConflict `json:"conflicts"`
	Warning   string         `json:"warning,omitempty"`
}

func engineVersion(data []byte) string {
	var project struct {
		Engine string `json:"engine_version"`
	}
	json.Unmarshal(data, &project)
	return project.Engine
}

func newerVersion(a, b string) bool {
	left, right := strings.Split(a, "."), strings.Split(b, ".")
	for i := range max(len(left), len(right)) {
		var x, y int
		if i < len(left) {
			x, _ = strconv.Atoi(left[i])
		}
		if i < len(right) {
			y, _ = strconv.Atoi(right[i])
		}
		if x != y {
			return x > y
		}
	}
	return false
}

func (s *collabSession) pull(ctx context.Context, choices []mergeChoice) (pullSummary, error) {
	summary := pullSummary{Conflicts: []fileConflict{}}
	reportCollabTransfer(ctx, "比對線上內容", 0, 0)
	head, err := s.remote.head(ctx)
	if err != nil {
		return summary, err
	}
	version, err := s.current(ctx, head)
	if err != nil {
		return summary, err
	}
	summary.Version = version.ID
	refs := s.state.Refs
	for name := range version.Files {
		refs = refs || strings.HasPrefix(name, "參考資料/")
	}
	local, err := collabInventory(s.root, refs)
	if err != nil {
		return summary, err
	}
	version.Files = collabDataFiles(version.Files)
	s.state.Base = collabDataFiles(s.state.Base)
	if cloud, mine := version.Files["project.json"], local["project.json"]; mine.Hash != "" && cloud.Hash != mine.Hash && cloud.Hash != s.state.Base["project.json"].Hash {
		there, err := s.file(ctx, head, cloud)
		if err != nil {
			return summary, err
		}
		here, err := collabLocalBytes(s.root, "project.json")
		if err != nil {
			return summary, err
		}
		if tools := (collabToolsError{engineVersion(there), engineVersion(here)}); tools.here != "" && newerVersion(tools.cloud, tools.here) {
			return summary, tools
		}
	}
	changes := collabCompare(s.state.Base, local, version.Files)
	if isProject(s.root.Name()) { // 設計稿由 downloadItems 逐筆同步
		changes = slices.DeleteFunc(changes, func(change collabDifference) bool { return isSharedDesignPath(change.Path) })
	}
	files := map[string]func() ([]byte, error){}
	content := func(data []byte) func() ([]byte, error) {
		return func() ([]byte, error) { return data, nil }
	}
	mine, err := s.renumber(ctx, head, version, local, changes)
	if err != nil {
		return summary, err
	}
	for name, data := range mine {
		files[name] = content(data)
	}
	picked := map[string]string{}
	for _, choice := range choices {
		picked[choice.ID] = choice.Use
	}
	used := map[string]bool{}
	// 本機還有未送出的修改時，打包檔要依兩邊合起來的原稿重新產生，不能只看其中一邊。
	mixed := slices.ContainsFunc(changes, func(change collabDifference) bool { return change.Kind == "local" })
	regenerate := false
	details := []activityDetail{}
	settle := func(name string) { // 線上這一版已處理完，成為新的共同版本
		if entry, present := version.Files[name]; present {
			s.state.Base[name] = entry
		} else {
			delete(s.state.Base, name)
		}
	}
	var activity *collabActivity
	done, total := 0, 0
	for _, change := range changes {
		name := change.Path
		entry, present := version.Files[name]
		describe := func(kind string) activityDetail {
			return activityDetail{Path: name, Kind: kind, Author: version.Author}
		}
		take := func() {
			total++
			files[name] = func() ([]byte, error) {
				data, err := s.file(ctx, head, entry)
				if err == nil {
					activity.refine(s.root, name, data, version.Author)
					done++
					reportCollabTransfer(ctx, "下載並驗證檔案", done, total)
				}
				return data, err
			}
		}
		switch change.Kind {
		case "same":
			settle(name)
		case "local":
			if present { // 更換金鑰時內容相同，但線上物件已換成新的
				s.state.Base[name] = entry
			}
		case "download":
			kind := "更新"
			if local[name].Hash == "" {
				kind = "新增"
			}
			details = append(details, describe(kind))
			take()
			s.state.Base[name] = entry
			summary.Count++
		case "remote-delete":
			details = append(details, describe("刪除"))
			files[name] = nil
			settle(name)
			summary.Count++
		case "conflict":
			conflict := fileConflict{Path: name, Kind: "file"}
			switch {
			case local[name].Hash == "":
				conflict.Kind = "deleted-here"
			case !present:
				conflict.Kind = "deleted-there"
			default:
				merged, chunks, err := s.merge(ctx, head, name, entry, mine[name], local[name], picked, used)
				if err == nil && len(chunks) == 0 {
					before, err := collabLocalBytes(s.root, name)
					if err != nil {
						return summary, err
					}
					pages := markdownActivityDetails(name, before, merged, version.Author)
					if len(pages) == 0 {
						pages = []activityDetail{describe("合併")}
					}
					details = append(details, pages...)
					files[name] = content(merged)
					s.state.Base[name] = entry
					summary.Merged++
					continue
				}
				if err != nil && !errors.Is(err, errMergeWhole) {
					return summary, err
				}
				if err != nil && isGeneratedAsset(name) { // 無法合併的打包檔採用線上版，再依合併後的原稿重新產生
					take()
					settle(name)
					summary.Merged++
					continue
				}
				if err == nil {
					conflict.Kind, conflict.Chunks = "text", chunks
				}
			}
			if conflict.Chunks == nil {
				// 圖檔、一邊刪除或沒有共同版本：整個檔案選一邊
				ask := &merger{name: name, choices: picked, used: used}
				switch ask.pick("", conflict.Kind, local[name].Hash, entry.Hash, false) {
				case "local":
					settle(name)
					regenerate = true
					details = append(details, describe("保留本機"))
					continue
				case "cloud":
					settle(name)
					summary.Count++
					if present {
						details = append(details, describe("更新"))
						take()
					} else {
						details = append(details, describe("刪除"))
						files[name] = nil
					}
					continue
				}
				conflict.Chunks = ask.chunks
			}
			if _, known := s.state.Base[name]; !known && s.state.Version == "" {
				s.state.Base[name] = collabFile{} // 記下這個檔案沒有共同版本，之後仍要整份選擇
			}
			summary.Conflicts = append(summary.Conflicts, conflict)
			details = append(details, describe("待確認"))
		}
	}
	for id, use := range picked {
		if use != "" && !used[id] {
			return summary, errors.New("要處理的內容已經變動，請重新同步後再確認一次")
		}
	}
	s.state.Version, s.state.NewProject, s.state.Handled, s.state.Refs = version.ID, false, version.Handled, refs
	s.recordPublishedVersion(version)
	activity = &collabActivity{}
	if slices.ContainsFunc(details, func(detail activityDetail) bool { return detail.Kind != "待確認" }) {
		s.recordActivity(collabActivity{ID: collabID(), Kind: "download", At: time.Now().UTC(), Author: s.state.Author,
			Version: version.ID, Count: summary.Count + summary.Merged, Pending: len(summary.Conflicts), Details: details, Report: true})
		activity = &s.state.Activity[len(s.state.Activity)-1]
	}
	if draft, ok := files[collabDraft]; ok && draft != nil {
		raw, err := collabLocalBytes(s.root, collabDraft)
		if err != nil {
			return summary, err
		}
		local[collabDraft] = collabFile{Hash: collabHash(raw), Size: len(raw)}
	}
	if err := installCollabFiles(s.root, files, local, s.state); err != nil {
		return summary, err
	}
	if regenerate || summary.Merged > 0 || mixed && summary.Count > 0 {
		reportCollabTransfer(ctx, "重新產生合併後的文件", 0, 0)
		summary.Warning = regenerateProject(ctx, s.root.Name())
	}
	return summary, nil
}

// refine 把整份 Markdown 的紀錄換成實際有變動的頁面。
func (a *collabActivity) refine(root *os.Root, name string, data []byte, author string) {
	if !strings.EqualFold(path.Ext(name), ".md") {
		return
	}
	before, err := collabLocalBytes(root, name)
	if err != nil && !errors.Is(err, fs.ErrNotExist) {
		return
	}
	if pages := markdownActivityDetails(name, before, data, author); len(pages) != 0 {
		a.Details = slices.DeleteFunc(a.Details, func(detail activityDetail) bool { return detail.Path == name })
		a.Details = append(a.Details, pages...)
	}
}

func (s *collabSession) merge(ctx context.Context, head, name string, entry collabFile, renumbered []byte, local collabFile, picked map[string]string, used map[string]bool) ([]byte, []mergeChunk, error) {
	base, ok := s.baseBytes(ctx, head, name)
	if !ok {
		return nil, nil, errMergeWhole
	}
	there, err := s.file(ctx, head, entry)
	if err != nil {
		return nil, nil, err
	}
	here := renumbered
	if here == nil {
		if here, err = s.localObject(name, local)(); err != nil {
			return nil, nil, err
		}
	}
	work := &merger{name: name, choices: picked, used: used}
	merged, err := work.file(base, here, there)
	return merged, work.chunks, err
}

// baseBytes 取回共同版本的內容；第二個值為 false 表示沒有可比對的共同版本。
func (s *collabSession) baseBytes(ctx context.Context, head, name string) ([]byte, bool) {
	entry, known := s.state.Base[name]
	if !known {
		return nil, s.state.Version != "" // 共同版本裡沒有：兩邊各自新增
	}
	if entry.Object == "" {
		return nil, false
	}
	data, err := s.file(ctx, head, entry)
	return data, err == nil
}

// renumber 找出兩邊各自編出的相同編號，回傳本機要改寫的檔案內容。
func (s *collabSession) renumber(ctx context.Context, head string, version collabVersion, local map[string]collabFile, changes []collabDifference) (map[string][]byte, error) {
	kinds := map[string]string{}
	for _, change := range changes {
		kinds[change.Path] = change.Kind
	}
	renames := recordRenames{}
	for _, family := range recordFamilies {
		if kinds[family.file] != "conflict" || local[family.file].Hash == "" || version.Files[family.file].Hash == "" {
			continue
		}
		base, ok := s.baseBytes(ctx, head, family.file)
		if !ok { // 沒有共同版本就無法判斷哪些編號是新的，交由使用者整份選擇
			continue
		}
		here, err := collabLocalBytes(s.root, family.file)
		if err != nil {
			return nil, err
		}
		there, err := s.file(ctx, head, version.Files[family.file])
		if err != nil {
			return nil, err
		}
		if err := renames.collect(family, base, here, there); err != nil {
			return nil, fmt.Errorf("無法讀取 %s：%w", family.file, err)
		}
	}
	out := map[string][]byte{}
	if len(renames) == 0 {
		return out, nil
	}
	names := []string{collabDraft}
	for name, kind := range kinds {
		if kind == "local" || kind == "conflict" {
			names = append(names, name)
		}
	}
	for _, name := range names {
		if !hasRecordIDs(name) {
			continue
		}
		data, err := collabLocalBytes(s.root, name)
		if errors.Is(err, fs.ErrNotExist) {
			continue
		}
		if err != nil {
			return nil, err
		}
		if changed := renames.apply(data); string(changed) != string(data) {
			out[name] = changed
		}
	}
	return out, nil
}

// regenerateProject 在兩邊內容合併後重跑專案的 sync.py，讓打包檔、首頁與統計符合合併結果。
func regenerateProject(ctx context.Context, dir string) string {
	script := filepath.Join(dir, "scripts", "sync.py")
	if _, err := os.Stat(script); err != nil {
		return ""
	}
	python := projectPython()
	if python == "" {
		return "已合併內容，但這台電腦找不到 Python，燈箱與統計要等有 Python 的成員同步後才會更新。"
	}
	ctx, cancel := context.WithTimeout(context.WithoutCancel(ctx), 5*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, python, script)
	cmd.Dir = dir
	cmd.Env = append(os.Environ(), "PYTHONUTF8=1", "PYTHONIOENCODING=utf-8", "PYTHONDONTWRITEBYTECODE=1")
	hideConsole(cmd)
	output, err := cmd.CombinedOutput()
	if err == nil {
		return ""
	}
	lines := strings.Split(strings.TrimSpace(string(output)), "\n")
	return "合併後的檢查有項目要修正，請 AI 執行 python3 scripts/sync.py 查看：" + strings.TrimSpace(lines[len(lines)-1])
}

func projectPython() string {
	var candidates []string
	if home, err := os.UserHomeDir(); err == nil {
		env := filepath.Join(home, "NewebDoc", "env", "python")
		candidates = append(candidates, filepath.Join(env, "bin", "python3"), filepath.Join(env, "python.exe"))
	}
	if runtime.GOOS == "windows" {
		candidates = append(candidates, "python")
	} else {
		candidates = append(candidates, "/opt/homebrew/bin/python3", "/usr/local/bin/python3")
		// 沒有開發者工具的 Mac，/usr/bin/python3 只會跳出安裝視窗。
		if runtime.GOOS != "darwin" || exec.Command("/usr/bin/xcode-select", "-p").Run() == nil {
			candidates = append(candidates, "python3")
		}
	}
	for _, candidate := range candidates {
		file, err := exec.LookPath(candidate)
		if err != nil {
			continue
		}
		cmd := exec.Command(file, "-c", "import sys; sys.exit(sys.version_info < (3, 9))")
		hideConsole(cmd)
		if cmd.Run() == nil {
			return file
		}
	}
	return ""
}

type collabPlan struct {
	Version string             `json:"version"`
	Stamp   string             `json:"stamp"`
	Changes []collabDifference `json:"changes"`
}

func (p collabPlan) changed() []collabDifference {
	return slices.DeleteFunc(slices.Clone(p.Changes), func(change collabDifference) bool { return change.Kind == "same" })
}

// pendingObjects 記下還沒完成提交的加密物件，連線中斷後重試時沿用，不必整批重傳。
// 由 collabMu 保護；內容或金鑰不同就是不同的物件。
var pendingObjects = map[string]collabFile{}

// publish 把本機內容送出成為線上最新版；stamp 為空時只回傳會送出的清單。
func (s *collabSession) publish(ctx context.Context, stamp, note string) (collabPlan, error) {
	id, objects := collabID(), pendingObjects
	for attempt := 0; ; attempt++ {
		plan, err := s.publishOnce(ctx, stamp, note, id, objects)
		// 其他人的補充或紀錄也會更新同一個分支。專案內容沒變時沿用已上傳的檔案再送一次。
		if stamp != "" && errors.Is(err, errCollabRace) && attempt < 5 {
			continue
		}
		return plan, err
	}
}

func (s *collabSession) publishOnce(ctx context.Context, stamp, note, id string, objects map[string]collabFile) (collabPlan, error) {
	var plan collabPlan
	head, err := s.remote.head(ctx)
	if err != nil {
		return plan, err
	}
	prior, err := s.current(ctx, head)
	if err != nil && !errors.Is(err, errCollabMissing) {
		return plan, err
	}
	if prior.ID != s.state.Version {
		return plan, errCollabStale
	}
	local, err := collabInventory(s.root, s.state.Refs)
	if err != nil {
		return plan, err
	}
	if local["index.html"].Hash == "" || local["project.json"].Hash == "" {
		return plan, errors.New("缺少 index.html 或 project.json，無法同步專案")
	}
	prior.Files = collabDataFiles(prior.Files)
	s.state.Base = collabDataFiles(s.state.Base)
	plan = collabPlan{Version: prior.ID, Changes: collabCompare(s.state.Base, local, prior.Files)}
	plan.Changes = slices.DeleteFunc(plan.Changes, func(change collabDifference) bool { return isSharedDesignPath(change.Path) })
	plan.Stamp = collabDigest([]any{prior.ID, local, s.state.Base})
	if stamp == "" {
		return plan, nil
	}
	if stamp != plan.Stamp {
		return plan, errors.New("同步時專案檔案又有變動，請等 AI 或其他程式寫完後再同步一次")
	}
	for _, change := range plan.Changes {
		if change.Kind == "conflict" || change.Kind == "download" || change.Kind == "remote-delete" {
			return plan, fmt.Errorf("線上還有要先確認的差異：%s", change.Path)
		}
	}
	version := collabVersion{ID: id, Parent: prior.ID, Author: s.state.Author, At: time.Now().UTC(), Note: note,
		Files: make(map[string]collabFile, len(local)), Handled: prior.Handled}
	writes := map[string]func() ([]byte, error){}
	scope := s.invite.Project + "\n" + collabHash(s.invite.Key) + "\n"
	for name, entry := range prior.Files {
		if isSharedDesignPath(name) {
			version.Files[name] = entry
		}
	}
	for name, entry := range local {
		if isSharedDesignPath(name) {
			continue
		}
		if old := prior.Files[name]; old.Hash == entry.Hash {
			version.Files[name] = old
			continue
		}
		key := scope + name + "\n" + entry.Hash
		if objects[key].Object == "" {
			entry.Object = collabID()
			objects[key] = entry
		}
		entry = objects[key]
		version.Files[name] = entry
		s.put(writes, s.invite.objectPath(entry.Object), s.localObject(name, entry))
	}
	s.putJSON(writes, collabCurrent, version)
	s.putJSON(writes, "versions/"+version.ID, version)
	if err := s.remote.commit(ctx, head, writes); err != nil {
		seenHead, checkErr := s.remote.head(ctx)
		if checkErr != nil {
			return plan, err
		}
		seen, checkErr := s.current(ctx, seenHead)
		if checkErr != nil || seen.ID != version.ID {
			return plan, err
		}
	}
	maps.DeleteFunc(objects, func(key string, _ collabFile) bool { return strings.HasPrefix(key, scope) })
	s.state.Base = maps.Clone(version.Files)
	s.state.Version, s.state.NewProject, s.state.Handled = version.ID, false, version.Handled
	plan.Version = version.ID
	details := []activityDetail{}
	changed := plan.changed()
	for _, change := range changed {
		kind := "更新"
		if local[change.Path].Hash == "" {
			kind = "刪除"
		} else if prior.Files[change.Path].Hash == "" {
			kind = "新增"
		}
		if strings.EqualFold(path.Ext(change.Path), ".md") {
			var before, after []byte
			var detailErr error
			if old := prior.Files[change.Path]; old.Object != "" {
				before, detailErr = s.file(ctx, head, old)
			}
			if detailErr == nil && local[change.Path].Hash != "" {
				after, detailErr = collabLocalBytes(s.root, change.Path)
			}
			if detailErr == nil {
				if pages := markdownActivityDetails(change.Path, before, after, ""); len(pages) != 0 {
					details = append(details, pages...)
					continue
				}
			}
		}
		details = append(details, activityDetail{Path: change.Path, Kind: kind})
	}
	s.recordActivity(collabActivity{ID: version.ID, Kind: "publish", At: version.At, Author: version.Author,
		Version: version.ID, Count: len(changed), Note: version.Note, Details: details, Report: true})
	return plan, s.save()
}

type syncSummary struct {
	Download      pullSummary  `json:"download"`
	Items         itemDownload `json:"items"`
	UploadedItems int          `json:"uploadedItems"`
	Uploaded      int          `json:"uploaded"`
	Published     string       `json:"published,omitempty"`
	Stopped       string       `json:"stopped,omitempty"`
	HistoryError  string       `json:"historyError,omitempty"`
}

// openRound 回傳尚未收尾的 AI 處理輪次；規格可能只改到一半，這時不交換專案內容。
func openRound(root *os.Root) string {
	var history struct {
		Rounds []struct{ ID, Closed string }
	}
	if readCollabJSON(root, "AI處理紀錄.json", &history) != nil || len(history.Rounds) == 0 {
		return ""
	}
	if last := history.Rounds[len(history.Rounds)-1]; last.Closed == "" {
		return last.ID
	}
	return ""
}

func (s *collabSession) sync(ctx context.Context, choices []mergeChoice, decisions []itemDecision, send bool) syncSummary {
	result := syncSummary{Download: pullSummary{Conflicts: []fileConflict{}}, Items: itemDownload{Conflicts: []itemConflict{}}}
	fail := func(stage string, err error) syncSummary {
		result.Stopped = stage + "未完成：" + err.Error() + "。"
		s.logFailure("sync", err)
		return result
	}
	push := func() error {
		plan, err := s.publish(ctx, "", "")
		if err != nil {
			return err
		}
		changed := len(plan.changed())
		if plan.Version != "" && changed == 0 {
			return nil
		}
		if plan, err = s.publish(ctx, plan.Stamp, ""); err == nil {
			result.Published = plan.Version
			result.Uploaded += changed
		}
		return err
	}
	formal := true
	if id := openRound(s.root); id != "" {
		formal = false
		result.Stopped = "AI 處理輪次 " + id + " 還沒收尾，這次只同步補充與設計稿。請 AI 完成並收尾後再同步一次。"
	}
	if s.state.NewProject && s.state.Version == "" {
		if !formal {
			result.Stopped = "AI 處理輪次 " + openRound(s.root) + " 還沒收尾，請 AI 完成並收尾後再建立第一版。"
			return result
		}
		if err := push(); err != nil {
			return fail("上傳專案內容", err)
		}
	}
	for attempt := 0; ; attempt++ {
		if formal {
			pulled, err := s.pull(ctx, choices)
			var tools collabToolsError
			switch {
			case errors.As(err, &tools):
				formal = false
				result.Stopped = tools.Error() + "。補充與設計稿仍會同步。"
			case err != nil:
				return fail("取得線上內容", err)
			default:
				pulled.Count += result.Download.Count
				pulled.Merged += result.Download.Merged
				if pulled.Warning == "" {
					pulled.Warning = result.Download.Warning
				}
				result.Download, choices = pulled, nil
				if len(pulled.Conflicts) > 0 {
					formal = false
					result.Stopped = fmt.Sprintf("有 %d 個檔案兩邊都改過，請確認要保留的內容。你的專案內容還沒有送出。", len(pulled.Conflicts))
				}
			}
		}
		items, err := s.downloadItems(ctx, decisions)
		if err != nil {
			return fail("取得補充與設計稿", err)
		}
		items.Applied += result.Items.Applied
		items.Settled += result.Items.Settled
		result.Items, decisions = items, nil
		if !send {
			break
		}
		if formal {
			err := push()
			if errors.Is(err, errCollabStale) && attempt < 4 {
				continue
			}
			if err != nil {
				return fail("上傳專案內容", err)
			}
		}
		if result.UploadedItems, err = s.uploadItems(ctx, formal); err != nil {
			return fail("上傳補充與設計稿", err)
		}
		break
	}
	if err := s.fetchSyncHistory(ctx); err != nil {
		result.HistoryError = err.Error()
	}
	return result
}
