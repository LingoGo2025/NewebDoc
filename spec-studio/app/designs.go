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

var designPage = regexp.MustCompile(`^[A-Z][A-Z0-9_-]{0,31}$`)
var designID = regexp.MustCompile(`^[a-f0-9]{32}$`)
var designMu sync.Mutex

type designRecord struct {
	ID      string `json:"id"`
	Title   string `json:"title"`
	Target  string `json:"target,omitempty"`
	Created string `json:"created"`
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

func handleDesigns(w http.ResponseWriter, r *http.Request) {
	page := r.URL.Query().Get("page")
	if !designPage.MatchString(page) {
		http.Error(w, "頁面編號格式不符", http.StatusBadRequest)
		return
	}
	folder := designFolder(page)
	if r.Method != http.MethodGet && r.Method != http.MethodPost {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}

	var record designRecord
	var svg []byte
	if r.Method == http.MethodPost {
		record.Title = strings.TrimSpace(r.URL.Query().Get("title"))
		record.Target = r.URL.Query().Get("target")
		mode := r.URL.Query().Get("mode")
		if record.Title == "" || !utf8.ValidString(record.Title) || utf8.RuneCountInString(record.Title) > 80 ||
			(mode != "add" && mode != "replace") ||
			(mode == "add" && record.Target != "") ||
			(mode == "replace" && record.Target != "desktop" && record.Target != "mobile" &&
				(!strings.HasPrefix(record.Target, "state:") || len(record.Target) > 512)) {
			http.Error(w, "請填寫名稱，並選擇新增或指定取代的畫面", http.StatusBadRequest)
			return
		}
		var err error
		svg, err = io.ReadAll(http.MaxBytesReader(w, r.Body, maxDesignSize))
		if err != nil || !validDesignSVG(svg) {
			http.Error(w, "請選擇有效的 SVG 檔案（上限 10 MB）", http.StatusBadRequest)
			return
		}
		record.ID = hex.EncodeToString(randomDesignID())
		record.Created = time.Now().Format(time.RFC3339)
	}

	designMu.Lock()
	defer designMu.Unlock()
	items, err := readDesigns(folder)
	if err == nil && r.Method == http.MethodPost {
		filename := filepath.Join(folder, record.ID+".svg")
		err = writeFile(filename, svg)
		if err == nil {
			items = append(items, record)
			data, _ := json.Marshal(items)
			err = writeFile(filepath.Join(folder, "index.json"), data)
			if err != nil {
				os.Remove(filename)
			}
		}
	}
	if err != nil {
		http.Error(w, "無法讀取或儲存設計稿："+err.Error(), http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(items)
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
		!designPage.MatchString(parts[0]) || !designID.MatchString(strings.TrimSuffix(parts[1], ".svg")) || !strings.HasSuffix(parts[1], ".svg") {
		http.NotFound(w, r)
		return
	}
	// SVG 永遠以圖片載入；即使直接導覽也禁止執行文件內的程式與外部資源。
	w.Header().Set("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:")
	w.Header().Set("Content-Type", "image/svg+xml")
	http.ServeFile(w, r, filepath.Join(designFolder(parts[0]), parts[1]))
}
