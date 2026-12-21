package main

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"encoding/xml"
	"errors"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

const maxDesignSize = 10 << 20
const maxPNGDesignSize = 64 << 20

var designPage = regexp.MustCompile(`^[A-Z][A-Z0-9_-]{0,31}$`)
var designID = regexp.MustCompile(`^[a-f0-9]{32}$`)
var designMu sync.Mutex

type designRecord struct {
	Reply       string      `json:"reply,omitempty"`
	Description string      `json:"description,omitempty"`
	Format      string      `json:"format,omitempty"`
	ImageID     string      `json:"imageId,omitempty"`
	ID          string      `json:"id"`
	Title       string      `json:"title"`
	Target      string      `json:"target,omitempty"`
	Created     string      `json:"created"`
	Origin      string      `json:"origin,omitempty"`
	Reviewed    bool        `json:"reviewed,omitempty"`
	Shared      *itemOrigin `json:"shared,omitempty"`
}

func designFolder(page string) string {
	return filepath.Join(root, "assets", ".designs", page)
}

func readDesigns(folder string) ([]designRecord, error) {
	items := []designRecord{}
	data, err := os.ReadFile(filepath.Join(folder, "index.json"))
	if errors.Is(err, os.ErrNotExist) {
		return items, nil
	}
	if err != nil {
		return nil, err
	}
	err = json.Unmarshal(data, &items)
	return items, err
}

// CLI 提案逐筆放入待匯入區，App 在持有 designMu 時併入，避免覆蓋使用者的設計稿。
func importDesignProposals(folder string, items []designRecord, persist bool) ([]designRecord, error) {
	incoming := filepath.Join(folder, ".ai_proposals")
	files, err := os.ReadDir(incoming)
	if errors.Is(err, os.ErrNotExist) {
		return items, nil
	}
	if err != nil {
		return nil, err
	}
	known := make(map[string]bool, len(items))
	for _, item := range items {
		known[item.ID] = true
	}
	var imported []string
	count := len(items)
	for _, file := range files {
		name := file.Name()
		id := strings.TrimSuffix(name, ".json")
		if file.IsDir() || id == name || !designID.MatchString(id) {
			continue
		}
		path := filepath.Join(incoming, name)
		if !known[id] {
			data, err := os.ReadFile(path)
			if err != nil {
				return nil, err
			}
			var proposal designRecord
			if err := json.Unmarshal(data, &proposal); err != nil {
				return nil, err
			}
			if proposal.ID != id || proposal.Title == "" || (proposal.Format != "png" && proposal.Format != "svg") {
				return nil, errors.New("設計稿提案資料格式不符：" + name)
			}
			proposal.Origin, proposal.Reviewed = "ai", false
			proposal.Target, proposal.Reply, proposal.ImageID = "", "", ""
			items = append(items, proposal)
		}
		imported = append(imported, path)
	}
	if !persist {
		return items, nil
	}
	if len(items) != count {
		if err := saveDesigns(folder, items, designRecord{}, nil, ""); err != nil {
			return nil, err
		}
	}
	for _, path := range imported {
		if err := os.Remove(path); err != nil && !errors.Is(err, os.ErrNotExist) {
			return nil, err
		}
	}
	return items, nil
}

func validDesignSVG(data []byte) bool {
	decoder := xml.NewDecoder(bytes.NewReader(bytes.TrimPrefix(data, []byte{0xef, 0xbb, 0xbf})))
	depth, seen := 0, false
	for {
		token, err := decoder.Token()
		if err == io.EOF {
			return seen && depth == 0
		}
		if err != nil {
			return false
		}
		switch node := token.(type) {
		case xml.StartElement:
			if depth == 0 {
				if seen || node.Name.Local != "svg" || node.Name.Space != "http://www.w3.org/2000/svg" {
					return false
				}
				seen = true
			}
			depth++
		case xml.EndElement:
			depth--
		case xml.CharData:
			if depth == 0 && len(bytes.TrimSpace(node)) != 0 {
				return false
			}
		case xml.Directive:
			return false
		}
	}
}

func (record designRecord) imageName() string {
	id := record.ImageID
	if id == "" {
		id = record.ID
	}
	if record.Format == "png" {
		return id + ".png"
	}
	return id + ".svg"
}

func handleDesigns(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	page := q.Get("page")
	if !designPage.MatchString(page) {
		http.Error(w, "頁面編號格式不符", http.StatusBadRequest)
		return
	}
	folder := designFolder(page)
	mode := q.Get("mode")
	record := designRecord{
		ID: q.Get("id"), Title: strings.TrimSpace(q.Get("title")),
		Description: strings.TrimSpace(q.Get("description")), Target: q.Get("target"), Reply: strings.TrimSpace(q.Get("reply")),
	}
	var image []byte
	switch r.Method {
	case http.MethodGet:
	case http.MethodPost:
		if mode != "delete" && mode != "reply" && mode != "review" && (record.Title == "" || !utf8.ValidString(record.Title) ||
			utf8.RuneCountInString(record.Title) > 80 || !utf8.ValidString(record.Description) ||
			utf8.RuneCountInString(record.Description) > 2000) {
			http.Error(w, "請填寫設計稿名稱（最多 80 字），說明最多 2000 字。", http.StatusBadRequest)
			return
		}
		if mode == "reply" && (record.Reply == "" || !utf8.ValidString(record.Reply) || utf8.RuneCountInString(record.Reply) > 2000) {
			http.Error(w, "請填寫 AI 回覆（最多 2000 字）。", http.StatusBadRequest)
			return
		}
		if mode != "reply" {
			record.Reply = ""
		}
		switch mode {
		case "add", "replace":
			if (mode == "add" && record.Target != "") ||
				(mode == "replace" && record.Target != "desktop" && record.Target != "mobile" &&
					(!strings.HasPrefix(record.Target, "state:") || len(record.Target) > 512)) {
				http.Error(w, "請選擇有效的畫面位置", http.StatusBadRequest)
				return
			}
			record.ID = hex.EncodeToString(randomDesignID())
			record.Created = time.Now().Format(time.RFC3339)
		case "edit", "delete", "reply", "review":
			if !designID.MatchString(record.ID) {
				http.Error(w, "設計稿編號不符", http.StatusBadRequest)
				return
			}
		default:
			http.Error(w, "未知的儲存方式", http.StatusBadRequest)
			return
		}
		if mode == "add" || mode == "replace" || (mode == "edit" && q.Get("format") != "") {
			limit := int64(maxDesignSize)
			record.Format = q.Get("format")
			if record.Format == "png" {
				limit = maxPNGDesignSize
			}
			var err error
			image, err = io.ReadAll(http.MaxBytesReader(w, r.Body, limit))
			validPNG := len(image) >= 33 && bytes.HasPrefix(image, []byte("\x89PNG\r\n\x1a\n")) && string(image[12:16]) == "IHDR"
			if err != nil || (record.Format == "png" && !validPNG) ||
				((record.Format == "" || record.Format == "svg") && !validDesignSVG(image)) ||
				(record.Format != "" && record.Format != "svg" && record.Format != "png") {
				http.Error(w, "請選擇有效的圖片（SVG 上限 10 MB，PNG 上限 64 MB）", http.StatusBadRequest)
				return
			}
		}
	default:
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}

	designMu.Lock()
	defer designMu.Unlock()
	items, err := readDesigns(folder)
	if err == nil {
		items, err = importDesignProposals(folder, items, r.Method == http.MethodPost)
	}
	workspace, stateErr := os.OpenRoot(root)
	var state collabState
	if workspace != nil {
		defer workspace.Close()
		state, stateErr = readCollabState(workspace)
	}
	var device string
	if state.Project != "" && len(state.Items) != 0 {
		device, stateErr = collabDevice()
	}
	if err == nil && r.Method == http.MethodPost {
		err = stateErr
	}
	if err == nil && r.Method == http.MethodPost {
		var oldImage string
		switch mode {
		case "add", "replace":
			items = append(items, record)
		case "edit", "delete", "reply", "review":
			index := -1
			for i := range items {
				if items[i].ID == record.ID {
					index = i
					break
				}
			}
			if index < 0 {
				http.NotFound(w, r)
				return
			}
			previous := items[index]
			key := (sharedItem{Kind: "design", Page: page, ID: record.ID}).key()
			track := state.Items[key]
			if track.Device != "" && track.Device != device && q.Get("confirmShared") != track.Revision {
				http.Error(w, "這份設計稿來自其他裝置。請重新開啟頁面並確認變更。", http.StatusConflict)
				return
			}
			if mode == "delete" {
				if track.Revision != "" {
					if err := collabWrite(workspace, designDeleteMarker(key), nil, 0o600); err != nil {
						http.Error(w, "無法記錄設計稿刪除："+err.Error(), http.StatusInternalServerError)
						return
					}
				}
				oldImage = previous.imageName()
				items = append(items[:index], items[index+1:]...)
			} else if mode == "reply" {
				items[index].Reply = record.Reply
			} else if mode == "review" {
				if previous.Origin != "ai" {
					http.Error(w, "只有 AI 代填設計稿需要標記審閱", http.StatusBadRequest)
					return
				}
				items[index].Reviewed = true
			} else {
				if previous.Title != record.Title || previous.Description != record.Description || image != nil {
					previous.Reply = ""
					previous.Reviewed = false
				}
				previous.Title, previous.Description = record.Title, record.Description
				if image != nil {
					oldImage = previous.imageName()
					previous.ImageID = hex.EncodeToString(randomDesignID())
					previous.Format = record.Format
				}
				record = previous
				items[index] = record
			}
		}
		err = saveDesigns(folder, items, record, image, oldImage)
	}
	if err != nil {
		http.Error(w, "無法讀取或儲存設計稿："+err.Error(), http.StatusInternalServerError)
		return
	}
	for i := range items {
		key := (sharedItem{Kind: "design", Page: page, ID: items[i].ID}).key()
		track := state.Items[key]
		if track.Device != "" {
			items[i].Shared = &itemOrigin{ID: track.Revision, Author: track.Author, External: track.Device != device}
		}
	}
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(items)
}

func saveDesigns(folder string, items []designRecord, record designRecord, image []byte, oldImage string) error {
	if image != nil {
		if err := writeFile(filepath.Join(folder, record.imageName()), image); err != nil {
			return err
		}
	}
	data, _ := json.Marshal(items)
	if err := writeFile(filepath.Join(folder, "index.json"), data); err != nil {
		if image != nil {
			os.Remove(filepath.Join(folder, record.imageName()))
		}
		return err
	}
	if oldImage != "" {
		os.Remove(filepath.Join(folder, oldImage))
	}
	return nil
}

func randomDesignID() []byte {
	id := make([]byte, 16)
	// crypto/rand.Read 在 Go 1.24 以上保證填滿；系統亂數故障會終止程序。
	rand.Read(id)
	return id
}

func serveDesignImage(w http.ResponseWriter, r *http.Request) {
	parts := strings.Split(strings.TrimPrefix(r.URL.Path, "/__app/design-image/"), "/")
	if (r.Method != http.MethodGet && r.Method != http.MethodHead) || len(parts) != 2 ||
		!designPage.MatchString(parts[0]) || !designID.MatchString(strings.TrimSuffix(parts[1], filepath.Ext(parts[1]))) ||
		(filepath.Ext(parts[1]) != ".svg" && filepath.Ext(parts[1]) != ".png") {
		http.NotFound(w, r)
		return
	}
	// SVG 永遠以圖片載入；即使直接導覽也禁止執行文件內的程式與外部資源。
	w.Header().Set("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:")
	if strings.HasSuffix(parts[1], ".png") {
		w.Header().Set("Content-Type", "image/png")
	} else {
		w.Header().Set("Content-Type", "image/svg+xml")
	}
	http.ServeFile(w, r, filepath.Join(designFolder(parts[0]), parts[1]))
}
