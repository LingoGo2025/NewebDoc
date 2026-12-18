package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"time"
	"unsafe"
)

// detach：Windows 沒有「再次雙擊叫醒同一個程式」的問題，服務直接在本程序執行。
func detach(dir string) bool { return false }

// openWindow：優先用 Edge（Windows 10/11 內建）或 Chrome 的 App 視窗；都找不到就用預設瀏覽器。
func openWindow(url string) {
	var bases []string
	for _, k := range []string{"ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"} {
		if v := os.Getenv(k); v != "" {
			bases = append(bases, v)
		}
	}
	for _, rel := range []string{`Microsoft\Edge\Application\msedge.exe`, `Google\Chrome\Application\chrome.exe`} {
		for _, base := range bases {
			exe := filepath.Join(base, rel)
			if _, err := os.Stat(exe); err == nil {
				if exec.Command(exe, "--app="+url, "--window-size=1440,960").Start() == nil {
					return
				}
			}
		}
	}
	exec.Command("rundll32", "url.dll,FileProtocolHandler", url).Start()
}

func alert(title, msg string) {
	t, _ := syscall.UTF16PtrFromString(title)
	m, _ := syscall.UTF16PtrFromString(msg)
	syscall.NewLazyDLL("user32.dll").NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(m)), uintptr(unsafe.Pointer(t)), 0x30)
}

// chooseFolder：Windows 的執行檔一定在專案資料夾裡；找不到時只說明原因。
func chooseFolder() (string, bool) {
	alert("開啟設計文件", "請把「開啟設計文件_Win.exe」放在設計文件的資料夾裡（和「設計文件_AI工作區」同一層）再雙擊。\n若是在 zip 裡面直接點開，請先「解壓縮全部」。")
	return "", false
}

func closeWindow() {}

const singleWindow = false
const closePoll = 5 * time.Second
const closeGrace = 15 * time.Second

func lockProject() bool { return true }

func nativeWindowActive() bool { return false }
