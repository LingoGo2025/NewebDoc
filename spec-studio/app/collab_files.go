package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"maps"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
)

const (
	collabLocal     = ".ssk-collab"
	collabStateFile = collabLocal + "/state.json"
	collabDraft     = "assets/fill_pending.js"
	maxCollabFile   = 90 << 20
)

type collabFile struct {
	Object string `json:"object"`
	Hash   string `json:"hash"`
	Size   int    `json:"size"`
}

type collabState struct {
	Project       string                  `json:"project"`
	Repo          string                  `json:"repo"`
	Author        string                  `json:"author"`
	Version       string                  `json:"version"`
	Refs          bool                    `json:"refs"`
	Base          map[string]collabFile   `json:"base"`
	Handled       map[string]collabReview `json:"handled,omitempty"`
	Activity      []collabActivity        `json:"activity,omitempty"`
	Items         map[string]itemTrack    `json:"items,omitempty"`
	CreatorDevice string                  `json:"creatorDevice,omitempty"`
	NewProject    bool                    `json:"newProject,omitempty"`
}

func readCollabJSON(root *os.Root, name string, out any) error {
	f, err := root.Open(name)
	if err != nil {
		return err
	}
	defer f.Close()
	return json.NewDecoder(io.LimitReader(f, maxCollabFile)).Decode(out)
}

func readCollabState(root *os.Root) (collabState, error) {
	state := collabState{Base: map[string]collabFile{}}
	err := readCollabJSON(root, collabStateFile, &state)
	if errors.Is(err, fs.ErrNotExist) {
		return state, nil
	}
	if state.Base == nil {
		state.Base = map[string]collabFile{}
	}
	dropPersonalFiles(state.Base)
	return state, err
}

func collabWrite(root *os.Root, name string, data []byte, mode fs.FileMode) error {
	if err := root.MkdirAll(path.Dir(name), 0o700); err != nil {
		return err
	}
	tmp := path.Dir(name) + "/.tmp-" + collabID()
	f, err := root.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_EXCL, mode)
	if err != nil {
		return err
	}
	defer root.Remove(tmp)
	_, writeErr := f.Write(data)
	if err := errors.Join(writeErr, f.Close()); err != nil {
		return err
	}
	return root.Rename(tmp, name)
}

func writeCollabJSON(root *os.Root, name string, value any) error {
	data, err := json.MarshalIndent(value, "", "  ")
	if err != nil {
		return err
	}
	return collabWrite(root, name, data, 0o600)
}

func safeCollabPath(name string) bool {
	if !fs.ValidPath(name) || name == "." || !filepath.IsLocal(filepath.FromSlash(name)) || len(name) > 700 ||
		strings.ContainsAny(name, "\\:*?\"<>|\x00\r\n") {
		return false
	}
	for _, part := range strings.Split(name, "/") {
		if strings.HasSuffix(part, ".") || strings.HasSuffix(part, " ") {
			return false
		}
	}
	return true
}

func isProjectSkill(name string) bool {
	switch name {
	case ".claude/skills/spec-new/SKILL.md", ".claude/skills/spec-change/SKILL.md", ".claude/skills/sd-gen/SKILL.md":
		return true
	}
	return false
}

func isCollabTool(name string) bool {
	switch name {
	case "AGENTS.md", "CLAUDE.md", "GEMINI.md", ".github/copilot-instructions.md":
		return true
	}
	return strings.HasPrefix(name, "scripts/") || strings.HasPrefix(name, "規範/") || isProjectSkill(name)
}

func collabDataFiles(files map[string]collabFile) map[string]collabFile {
	data := make(map[string]collabFile, len(files))
	for name, file := range files {
		if !isCollabTool(name) {
			data[name] = file
		}
	}
	return data
}

// 個人的顯示設定只留在自己的電腦。0.80 以前的 App 會同步這些檔案，讀到舊的檔案清單時直接略過。
func isPersonalFile(name string) bool {
	switch name {
	case "assets/fill_home_visibility.json", "assets/fill_manual_marks.json", "assets/fill_viewer_layout.json":
		return true
	}
	return false
}

func dropPersonalFiles(files map[string]collabFile) {
	maps.DeleteFunc(files, func(name string, _ collabFile) bool { return isPersonalFile(name) })
}

func shareCollabFile(name string, refs bool) bool {
	if !safeCollabPath(name) || isPersonalFile(name) {
		return false
	}
	if name == ".github/copilot-instructions.md" || isProjectSkill(name) {
		return true
	}
	for i, part := range strings.Split(name, "/") {
		if strings.HasPrefix(part, ".") && !(i == 1 && part == ".designs" && strings.HasPrefix(name, "assets/")) {
			return false
		}
		part = strings.ToLower(part)
		switch part {
		case "__pycache__", "node_modules", "credentials.json", "secrets.json", "token.json",
			"storage_state.json", "storage-state.json", "cookies.json":
			return false
		}
	}
	switch name {
	case collabDraft, "assets/ai_note_proposals.js", "assets/ai_note_proposals.json":
		return false
	}
	top, _, nested := strings.Cut(name, "/")
	ext := strings.ToLower(path.Ext(name))
	if !nested {
		return ext == ".md" || name == "index.html" || name == "project.json" ||
			name == "AI處理紀錄.json" || name == "設計者補充刪除紀錄.json" || name == "決策清單.json" || name == "衝突檢查.json"
	}
	switch top {
	case "scripts":
		return ext == ".py" || ext == ".js"
	case "規範":
		return ext == ".md"
	case "assets", "screens", "flows", "architecture", "export", "重建":
		switch ext {
		case ".svg", ".png", ".jpeg", ".jpg", ".webp", ".gif", ".ico", ".html", ".md", ".js", ".json", ".css", ".puml", ".txt", ".woff", ".woff2", ".ttf", ".otf":
			// Website capture state may contain internal sessions. Publish the reconstructed drawings and specs instead.
			return top != "重建"
		}
	case "參考資料":
		switch ext {
		case ".md", ".txt", ".pdf", ".png", ".jpg", ".jpeg", ".svg", ".docx", ".xlsx", ".pptx", ".csv":
			return refs
		}
	}
	return false
}

func proposalCollabFile(name string, refs bool) bool {
	if name == collabDraft {
		return true
	}
	if !shareCollabFile(name, refs) || name == ".github/copilot-instructions.md" || isProjectSkill(name) ||
		strings.HasPrefix(name, "scripts/") || strings.HasPrefix(name, "規範/") {
		return false
	}
	return !(strings.HasPrefix(name, "assets/") && strings.HasSuffix(name, ".js"))
}

func collabLocalBytes(root *os.Root, name string) ([]byte, error) {
	if !safeCollabPath(name) {
		return nil, errors.New("協作檔案路徑無效")
	}
	pieces := strings.Split(name, "/")
	for j := range pieces {
		fileInfo, err := root.Lstat(strings.Join(pieces[:j+1], "/"))
		if err != nil {
			return nil, err
		}
		if fileInfo.Mode()&os.ModeSymlink != 0 || (j == len(pieces)-1 && !fileInfo.Mode().IsRegular()) {
			return nil, fmt.Errorf("協作只讀取一般檔案：%s", name)
		}
	}
	f, err := root.Open(name)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, maxCollabFile+1))
	if err != nil {
		return nil, err
	}
	if len(data) > maxCollabFile {
		return nil, fmt.Errorf("檔案超過協作單檔上限 90 MiB：%s", name)
	}
	if name == "project.json" {
		return collabProjectJSON(data, "", false)
	}
	return data, nil
}

func collabProjectJSON(data []byte, localPath string, keepLocal bool) ([]byte, error) {
	var project map[string]any
	if err := json.Unmarshal(bytes.TrimPrefix(data, []byte{0xef, 0xbb, 0xbf}), &project); err != nil || project == nil {
		return nil, errors.New("無法讀取 project.json")
	}
	kit, _ := project["kit"].(map[string]any)
	if kit != nil {
		delete(kit, "path")
		if keepLocal {
			kit["path"] = localPath
		}
	}
	out, err := json.MarshalIndent(project, "", "  ")
	return append(out, '\n'), err
}

func collabKitPath(root *os.Root) (configured string) {
	configured = "~/NewebDoc/spec-studio"
	var project struct{ Kit struct{ Path string } }
	if readCollabJSON(root, "project.json", &project) == nil && project.Kit.Path != "" {
		return project.Kit.Path
	}
	return
}

func collabInventory(root *os.Root, refs bool) (map[string]collabFile, error) {
	return inventoryCollabFiles(root, refs, func(name string, refs bool) bool {
		return !isCollabTool(name) && shareCollabFile(name, refs)
	})
}

func inventoryCollabFiles(root *os.Root, refs bool, allow func(string, bool) bool) (map[string]collabFile, error) {
	out := map[string]collabFile{}
	seen := map[string]bool{}
	err := fs.WalkDir(root.FS(), ".", func(name string, entry fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if entry.IsDir() {
			if name == "." {
				return nil
			}
			switch name {
			case ".claude", ".claude/skills", ".claude/skills/spec-new", ".claude/skills/spec-change", ".claude/skills/sd-gen":
				return nil
			}
			top, _, _ := strings.Cut(name, "/")
			switch top {
			case "scripts", "規範", "assets", "screens", "flows", "architecture", "export", ".github", "參考資料":
				if top == "參考資料" && !refs {
					return fs.SkipDir
				}
			default:
				return fs.SkipDir
			}
			if base := path.Base(name); base != ".designs" && base != ".github" && (strings.HasPrefix(base, ".") || base == "__pycache__" || base == "node_modules") {
				return fs.SkipDir
			}
			return nil
		}
		if !allow(name, refs) {
			return nil
		}
		data, err := collabLocalBytes(root, name)
		if err != nil {
			return err
		}
		if name == collabDraft && !hasCollabNotes(data) {
			return nil
		}
		key := strings.ToLower(name)
		if seen[key] {
			return fmt.Errorf("檔名僅大小寫不同，無法跨平台下載：%s", name)
		}
		seen[key] = true
		out[name] = collabFile{Hash: collabHash(data), Size: len(data)}
		return nil
	})
	return out, err
}

func hasCollabNotes(data []byte) bool {
	_, body, found := strings.Cut(string(data), "window.FILL_PENDING=")
	if !found {
		return len(bytes.TrimSpace(data)) != 0
	}
	var pending struct {
		Notes map[string]json.RawMessage `json:"notes"`
	}
	if json.Unmarshal([]byte(strings.TrimSuffix(strings.TrimSpace(body), ";")), &pending) != nil {
		return true
	}
	return len(pending.Notes) > 0
}

type collabDifference struct {
	Path string `json:"path"`
	Kind string `json:"kind"`
	Size int    `json:"size"`
}

func collabCompare(base, local, remote map[string]collabFile) []collabDifference {
	out := make([]collabDifference, 0)
	paths := make(map[string]bool)
	for name := range local {
		paths[name] = true
	}
	for name := range remote {
		paths[name] = true
	}
	for name := range base {
		paths[name] = true
	}
	for name := range paths {
		before, known := base[name]
		here, there := local[name], remote[name]
		var kind string
		switch {
		case here.Hash == there.Hash:
			kind = "same"
		case here.Hash == "" && there.Hash != "" && !known:
			kind = "download"
		case !known && there.Hash == "":
			kind = "local"
		case known && here.Hash == before.Hash && there.Hash == "":
			kind = "remote-delete"
		case known && here.Hash == before.Hash:
			kind = "download"
		case known && there.Hash == before.Hash:
			kind = "local"
		default:
			kind = "conflict"
		}
		size := there.Size
		if kind == "local" {
			size = here.Size
		}
		out = append(out, collabDifference{name, kind, size})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Path < out[j].Path })
	return out
}

type collabMove struct {
	Name string `json:"name"`
	Old  bool   `json:"old"`
	New  bool   `json:"new"`
}

const collabTransaction = collabLocal + "/transaction"

func recoverCollabTransaction(root *os.Root) error {
	var moves []collabMove
	err := readCollabJSON(root, collabTransaction+"/journal.json", &moves)
	if errors.Is(err, fs.ErrNotExist) {
		return root.RemoveAll(collabTransaction)
	}
	if err != nil {
		return err
	}
	if _, err := root.Stat(collabTransaction + "/complete"); err == nil {
		return root.RemoveAll(collabTransaction)
	}
	for i := len(moves) - 1; i >= 0; i-- {
		move := moves[i]
		if move.Name != collabStateFile && move.Name != collabDraft && !isPersonalFile(move.Name) && !shareCollabFile(move.Name, true) {
			return errors.New("同步交易的檔案路徑無效")
		}
		old, fresh := collabTransaction+"/old/"+move.Name, collabTransaction+"/new/"+move.Name
		if _, err := root.Lstat(old); err == nil {
			if err := root.Rename(old, move.Name); err != nil {
				return err
			}
		} else if !errors.Is(err, fs.ErrNotExist) {
			return err
		} else if !move.Old && move.New {
			if _, err := root.Lstat(fresh); errors.Is(err, fs.ErrNotExist) {
				if err := root.Remove(move.Name); err != nil && !errors.Is(err, fs.ErrNotExist) {
					return err
				}
			} else if err != nil {
				return err
			}
		}
	}
	return root.RemoveAll(collabTransaction)
}

func installCollabFiles(root *os.Root, files map[string]func() ([]byte, error), before map[string]collabFile, state collabState) (result error) {
	if err := recoverCollabTransaction(root); err != nil {
		return err
	}
	defer func() {
		if result != nil {
			if err := recoverCollabTransaction(root); err != nil {
				result = errors.Join(result, err)
			}
		}
	}()
	names := make([]string, 0, len(files)+1)
	for name := range files {
		names = append(names, name)
	}
	sort.Strings(names)
	names = append(names, collabStateFile)
	files[collabStateFile] = func() ([]byte, error) { return json.MarshalIndent(state, "", "  ") }
	moves := make([]collabMove, 0, len(names))
	for _, name := range names {
		if read := files[name]; read != nil {
			data, err := read()
			if err != nil {
				return err
			}
			if name == "project.json" {
				data, err = collabProjectJSON(data, collabKitPath(root), true)
				if err != nil {
					return err
				}
			}
			mode := fs.FileMode(0o644)
			if name == collabStateFile {
				mode = 0o600
			}
			if err := collabWrite(root, collabTransaction+"/new/"+name, data, mode); err != nil {
				return err
			}
		}
		var exists bool
		if name == collabStateFile {
			_, err := root.Lstat(name)
			if err != nil && !errors.Is(err, fs.ErrNotExist) {
				return err
			}
			exists = err == nil
		} else {
			data, err := collabLocalBytes(root, name)
			if err != nil && !errors.Is(err, fs.ErrNotExist) {
				return err
			}
			var found string
			exists = err == nil
			if exists {
				found = collabHash(data)
			}
			if found != before[name].Hash {
				return fmt.Errorf("同步時本機檔案又有變動，請再同步一次：%s", name)
			}
		}
		moves = append(moves, collabMove{name, exists, files[name] != nil})
	}
	if err := writeCollabJSON(root, collabTransaction+"/journal.json", moves); err != nil {
		return err
	}
	for _, move := range moves {
		if err := root.MkdirAll(path.Dir(move.Name), 0o755); err != nil {
			return err
		}
		if move.Old {
			old := collabTransaction + "/old/" + move.Name
			if err := root.MkdirAll(path.Dir(old), 0o700); err != nil {
				return err
			}
			if err := root.Rename(move.Name, old); err != nil {
				return err
			}
		}
		if move.New {
			if err := root.Rename(collabTransaction+"/new/"+move.Name, move.Name); err != nil {
				return err
			}
		}
	}
	if err := collabWrite(root, collabTransaction+"/complete", nil, 0o600); err != nil {
		return err
	}
	return root.RemoveAll(collabTransaction)
}
