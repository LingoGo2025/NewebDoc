// 開啟設計文件：雙擊後在本機開一個只給自己用的小服務，用 Chrome／Edge 的 App 視窗打開專案的 index.html，
// 讓網頁（scripts/fill.js）不必選資料夾就能把燈箱裡編輯的內容寫回專案。
//
// 文件與編輯介面由專案網頁提供。執行檔負責視窗、本機服務與受控的專案檔案存取。
// 本程式只提供：
//   - 讀取：專案資料夾裡的檔案（以「.」開頭的檔案與資料夾不提供，也不列出資料夾內容）
//   - 寫入：補充走 /__app/write；設計稿走 /__app/designs。兩者都須帶啟動時產生的 token。
//   - 心跳：GET /__app/ping；網頁關掉一段時間沒有心跳就自動結束
//
// 送出 index.html 時在 </head> 前注入 window.SSK_APP = {token, version}，fill.js 依此判斷自己在 App 裡。
// 只聽 127.0.0.1、檢查 Host 與 Origin，其他網站不能讀寫。產生方式：python3 tools/build_app.py。
package main

import (
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	_ "embed"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
)

//go:embed app-icon.ico
var appIcon []byte

const appVersion = 6

var (
	writable    = regexp.MustCompile(`^assets/fill_[A-Za-z0-9_-]+\.(js|json)$`)
	token       string
	collabToken string
	root        string
	origin      string
	mu          sync.Mutex
	lastSeen    time.Time
	byeAt       time.Time
	portalSeen  time.Time
)

func main() {
	logFile, _ := os.OpenFile(filepath.Join(os.TempDir(), "ssk-app.log"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o600)
	if logFile != nil {
		log.SetOutput(logFile)
	}
	serve := len(os.Args) > 2 && os.Args[1] == "--serve"
	var err error
	if serve {
		root = os.Args[2]
	} else if root, err = findRoot(); err != nil {
		fail(err.Error())
	}
	if !serve {
		// 同一個專案已經開著：交由已啟動的服務處理
		if url, ok := running(root); ok {
			log.Printf("沿用已開著的服務：%s", url)
			return
		}
		// Mac：雙擊的程式要馬上結束，服務改由背景的子程序執行；否則再次雙擊時系統會叫醒還在跑的程式而顯示「沒有回應」
		if detach(root) {
			return
		}
	}
	if !lockProject() {
		return
	}
	buf := make([]byte, 24)
	if _, err := rand.Read(buf); err != nil {
		fail("無法產生安全碼：" + err.Error())
	}
	token = hex.EncodeToString(buf)
	collabToken = hex.EncodeToString(randomBytes(24))
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		fail("無法啟動本機服務：" + err.Error())
	}
	port := ln.Addr().(*net.TCPAddr).Port
	origin = fmt.Sprintf("http://127.0.0.1:%d", port)
	log.Printf("專案：%s｜網址：%s/", root, origin)
	saveState()
	go watch()
	go func() {
		time.Sleep(200 * time.Millisecond)
		show(workspaceURL())
	}()
	if err := http.Serve(ln, http.HandlerFunc(handle)); err != nil {
		fail("本機服務中斷：" + err.Error())
	}
}

func show(url string) {
	if f := os.Getenv("SSK_APP_URL_FILE"); f != "" { // 測試用：只寫出網址，不開視窗
		os.WriteFile(f, []byte(url), 0o600)
		return
	}
	openWindow(url)
}

// 狀態檔：記下每個專案目前服務的網址與 token（只有自己讀得到），再次雙擊時沿用。
type state struct {
	URL   string `json:"url"`
	Token string `json:"token"`
	PID   int    `json:"pid"`
}

func statePath(dir string) string {
	base, err := os.UserCacheDir()
	if err != nil {
		base = os.TempDir()
	}
	sum := sha256.Sum256([]byte(dir))
	return filepath.Join(base, "ssk-app", hex.EncodeToString(sum[:8])+".json")
}

func saveState() {
	path := statePath(root)
	os.MkdirAll(filepath.Dir(path), 0o700)
	data, _ := json.Marshal(state{origin + "/", token, os.Getpid()})
	os.WriteFile(path, data, 0o600)
}

func running(dir string) (string, bool) {
	data, err := os.ReadFile(statePath(dir))
	var st state
	if err != nil || json.Unmarshal(data, &st) != nil || st.URL == "" {
		return "", false
	}
	req, _ := http.NewRequest(http.MethodPost, st.URL+"__app/open", nil)
	req.Header.Set("X-SSK-Token", st.Token)
	resp, err := (&http.Client{Timeout: 2 * time.Second}).Do(req)
	if err != nil {
		return "", false
	}
	resp.Body.Close()
	return st.URL, resp.StatusCode == http.StatusNoContent
}

var quitOnce sync.Once

func quit(code int) {
	quitOnce.Do(func() {
		closeWindow()
		if data, err := os.ReadFile(statePath(root)); err == nil && strings.Contains(string(data), fmt.Sprintf(`"pid":%d}`, os.Getpid())) {
			os.Remove(statePath(root))
		}
		os.Exit(code)
	})
}

// workDir：專案內容所在的子資料夾（外層只放本程式；AI 打開這一層工作）。
const workDir = "設計文件_AI工作區"

func namedWorkspace(name string) string {
	clean := strings.Map(func(r rune) rune {
		if r < 32 || strings.ContainsRune(`\/:*?"<>|`, r) {
			return '_'
		}
		return r
	}, name)
	chars := []rune(strings.Trim(clean, " ."))
	if len(chars) > 72 {
		chars = chars[:72]
	}
	clean = strings.TrimRight(string(chars), " .")
	if clean == "" {
		clean = "專案"
	}
	return clean + "_" + workDir
}

func findWorkspace(outer string) (string, error) {
	var workspace string
	entries, err := os.ReadDir(outer)
	if err != nil {
		return "", err
	}
	for _, entry := range entries {
		name := entry.Name()
		if entry.IsDir() && (name == workDir || strings.HasSuffix(name, "_"+workDir)) {
			candidate := filepath.Join(outer, name)
			if isProject(candidate) {
				if workspace != "" {
					return "", fmt.Errorf("%s 內有多個 AI 工作區，請選指定的工作區", outer)
				}
				workspace = candidate
			}
		}
	}
	return workspace, nil
}

// findRoot：執行檔（Mac 為 .app）所在的資料夾裡的「設計文件_AI工作區」；舊結構（同一層就有 index.html）也接受。
// 找不到時請使用者選。
func findRoot() (string, error) {
	exe, err := os.Executable()
	if err == nil {
		exe, _ = filepath.EvalSymlinks(exe)
		dir := filepath.Dir(exe)
		if i := strings.LastIndex(dir, ".app"+string(filepath.Separator)+"Contents"); i >= 0 {
			dir = filepath.Dir(dir[:i+4])
		}
		if workspace, err := findWorkspace(dir); workspace != "" || err != nil {
			return workspace, err
		}
		if isProject(dir) {
			return dir, nil
		}
		if marker, err := os.Stat(filepath.Join(dir, "spec-studio-collaboration-trial.txt")); err == nil && marker.Mode().IsRegular() {
			workspace := filepath.Join(dir, workDir)
			return workspace, os.MkdirAll(workspace, 0o700)
		}
	}
	dir, ok := chooseFolder()
	if !ok {
		os.Exit(0)
	}
	if workspace, err := findWorkspace(dir); workspace != "" || err != nil {
		return workspace, err
	}
	if !isProject(dir) {
		if items, err := os.ReadDir(dir); err == nil && len(items) == 0 {
			return dir, nil // 空資料夾可加入並下載第一版
		}
		return "", fmt.Errorf("這個資料夾裡沒有設計文件（index.html）：\n%s\n\n請選有「%s」的那一層。", dir, workDir)
	}
	return dir, nil
}

func isProject(dir string) bool {
	st, err := os.Stat(filepath.Join(dir, "index.html"))
	return err == nil && !st.IsDir()
}

// Windows 的瀏覽器視窗與 Mac 的原生視窗都沿用網頁標題。
func projectName(dir string) string {
	data, err := os.ReadFile(filepath.Join(dir, "project.json"))
	if err != nil {
		return ""
	}
	var project struct {
		Name string `json:"name"`
	}
	if err := json.Unmarshal(bytes.TrimPrefix(data, []byte("\xef\xbb\xbf")), &project); err != nil {
		return ""
	}
	return strings.TrimSpace(project.Name)
}

func projectWindowTitle(dir string) string {
	name := projectName(dir)
	if name == "" {
		return "開啟設計文件"
	}
	return name + "｜開啟設計文件"
}

func windowTitleScript(dir string) string {
	title, _ := json.Marshal(projectWindowTitle(dir))
	return `document.addEventListener("DOMContentLoaded",()=>{document.title=` + string(title) + `;},{once:true});`
}

func fail(msg string) {
	log.Print(msg)
	alert("開啟設計文件", msg)
	quit(1)
}

// watch：網頁每 30 秒送心跳；網頁關掉（收到 bye 後 15 秒沒有新心跳）、一開始 3 分鐘或之後 2 分鐘都沒有心跳就結束。
func watch() {
	start := time.Now()
	for range time.Tick(closePoll) {
		if nativeWindowActive() {
			continue
		}
		mu.Lock()
		seen, bye, portal := lastSeen, byeAt, portalSeen
		mu.Unlock()
		switch {
		case seen.IsZero() && time.Since(start) > 3*time.Minute:
		// The design document's pagehide beacon can arrive after the collaboration page loads.
		case !bye.IsZero() && bye.After(seen) && time.Since(bye) > closeGrace && time.Since(portal) > 45*time.Second:
		case !seen.IsZero() && time.Since(seen) > 2*time.Minute:
		default:
			continue
		}
		log.Print("網頁已關閉，結束")
		quit(0)
	}
}

func handle(w http.ResponseWriter, r *http.Request) {
	if "http://"+r.Host == collaborationOrigin() {
		handleCollaborationPortal(w, r)
		return
	}
	if "http://"+r.Host != origin {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	urlPath := r.URL.Path
	if urlPath == "/__app/collab-launch.js" && r.Method == http.MethodGet {
		w.Header().Set("Content-Type", "text/javascript; charset=utf-8")
		io.WriteString(w, collabLaunch)
		return
	}
	if (urlPath == "/__app/icon.ico" || urlPath == "/favicon.ico") && (r.Method == http.MethodGet || r.Method == http.MethodHead) {
		w.Header().Set("Content-Type", "image/x-icon")
		w.Header().Set("Content-Length", fmt.Sprint(len(appIcon)))
		if r.Method == http.MethodGet {
			w.Write(appIcon)
		}
		return
	}
	if strings.HasPrefix(urlPath, "/__app/design-image/") {
		serveDesignImage(w, r)
		return
	}
	if strings.HasPrefix(urlPath, "/__app/") {
		api(w, r, strings.TrimPrefix(urlPath, "/__app/"))
		return
	}
	if r.Method != http.MethodGet && r.Method != http.MethodHead {
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
		return
	}
	rel := strings.TrimPrefix(path.Clean("/"+urlPath), "/")
	if rel == "" {
		rel = "index.html"
	}
	if strings.Contains(rel, "\\") || !filepath.IsLocal(filepath.FromSlash(rel)) {
		http.NotFound(w, r)
		return
	}
	for _, part := range strings.Split(rel, "/") {
		if strings.HasPrefix(part, ".") {
			http.NotFound(w, r)
			return
		}
	}
	full := filepath.Join(root, filepath.FromSlash(rel))
	if rel == "index.html" {
		w.Header().Set("Content-Security-Policy", "frame-ancestors "+collaborationOrigin())
		mu.Lock()
		lastSeen = time.Now()
		mu.Unlock()
		if r.Method == http.MethodGet && r.URL.Query().Get("ssk-workspace") != "1" && needsCollabPackage() {
			http.Redirect(w, r, collaborationOrigin()+"/__app/collab-page", http.StatusFound)
			return
		}
		data, err := os.ReadFile(full)
		if err != nil {
			if !os.IsNotExist(err) {
				http.Error(w, err.Error(), http.StatusInternalServerError)
				return
			}
			data = []byte(`<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>開啟設計文件</title></head><body><main class="ssk-collab-welcome"><h1>開啟設計文件</h1><p>加入協作專案並同步，開始檢視與編輯。</p></main></body></html>`)
		}
		tag := fmt.Sprintf(`<link rel="icon" href="/__app/icon.ico" type="image/x-icon"><script>window.SSK_APP={token:%q,version:%d,collaboration:%q};%s</script><script src="/__app/collab-launch.js" defer></script>`, token, appVersion, workspaceURL(), windowTitleScript(root))
		html := string(data)
		if i := strings.Index(html, "</head>"); i >= 0 {
			html = html[:i] + tag + html[i:]
		} else {
			html = tag + html
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		io.WriteString(w, html)
		return
	}
	if st, err := os.Stat(full); err != nil || st.IsDir() {
		http.NotFound(w, r)
		return
	}
	if r.URL.Query().Get("download") == "1" && strings.HasPrefix(rel, "export/版本/") && strings.HasSuffix(rel, ".html") {
		page, err := os.ReadFile(full)
		if err != nil {
			http.Error(w, err.Error(), http.StatusInternalServerError)
			return
		}
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(embedVersionImages(page))
		return
	}
	http.ServeFile(w, r, full)
}

var versionImage = regexp.MustCompile(`src="\.\./圖/([0-9a-f]+\.svg)"`)

// embedVersionImages 把各版共用的示意圖放進同一個檔案，下載後寄給 RD 才看得到圖。讀不到的圖保留原本的路徑。
func embedVersionImages(page []byte) []byte {
	return versionImage.ReplaceAllFunc(page, func(found []byte) []byte {
		name := string(versionImage.FindSubmatch(found)[1])
		data, err := os.ReadFile(filepath.Join(root, "export", "版本", "圖", name))
		if err != nil {
			return found
		}
		return []byte(`src="data:image/svg+xml;base64,` + base64.StdEncoding.EncodeToString(data) + `"`)
	})
}

func needsCollabPackage() bool {
	work, err := os.OpenRoot(root)
	if err != nil {
		return false
	}
	defer work.Close()
	if !pendingCollabPackage(work) {
		return false
	}
	state, err := readCollabState(work)
	return err == nil && state.Project == ""
}

func api(w http.ResponseWriter, r *http.Request, name string) {
	key := r.Header.Get("X-SSK-Token")
	if key == "" {
		key = r.URL.Query().Get("token") // sendBeacon 不能帶標頭
	}
	if key != token || (r.Header.Get("Origin") != "" && r.Header.Get("Origin") != origin) {
		http.Error(w, "forbidden", http.StatusForbidden)
		return
	}
	mu.Lock()
	switch name {
	case "ping", "write", "designs":
		lastSeen = time.Now()
	case "bye":
		byeAt = time.Now()
	}
	mu.Unlock()
	switch name {
	case "open":
		if r.Method != http.MethodPost {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		if singleWindow {
			mu.Lock()
			closing := !nativeWindowActive() && byeAt.After(lastSeen)
			mu.Unlock()
			if closing {
				w.WriteHeader(http.StatusConflict)
				return
			}
		} else {
			go show(workspaceURL())
		}
		w.WriteHeader(http.StatusNoContent)
	case "ping", "bye":
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, `{"ok":true,"version":%d}`, appVersion)
	case "designs":
		handleDesigns(w, r)
	case "write":
		if r.Method != http.MethodPost {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		rel := r.URL.Query().Get("path")
		if !writable.MatchString(rel) {
			http.Error(w, "這個檔案不允許寫入："+rel, http.StatusForbidden)
			return
		}
		body, err := io.ReadAll(io.LimitReader(r.Body, 5<<20+1))
		if err != nil || len(body) > 5<<20 {
			http.Error(w, "內容太大或讀取失敗", http.StatusBadRequest)
			return
		}
		if rel == collabDraft {
			designMu.Lock()
			defer designMu.Unlock()
			if revision := r.Header.Get("X-SSK-Draft-Revision"); revision != "" {
				workspace, err := os.OpenRoot(root)
				if err != nil {
					http.Error(w, err.Error(), http.StatusInternalServerError)
					return
				}
				defer workspace.Close()
				current, _, err := readItemDraft(workspace)
				if err != nil {
					http.Error(w, err.Error(), http.StatusInternalServerError)
					return
				}
				if revision != "draft:"+current.SyncRevision {
					http.Error(w, "補充已在另一個視窗或下載時更新，請先重新載入並比對。本次修改仍在目前視窗。", http.StatusConflict)
					return
				}
			}
		}
		if err := writeFile(filepath.Join(root, filepath.FromSlash(rel)), body); err != nil {
			log.Print("寫入失敗：", err)
			http.Error(w, "寫入失敗："+err.Error(), http.StatusInternalServerError)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		io.WriteString(w, `{"ok":true}`)
	default:
		http.NotFound(w, r)
	}
}

func writeFile(path string, body []byte) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, body, 0o644); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}
