package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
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

func chooseFolder() (string, bool) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	ole := syscall.NewLazyDLL("ole32.dll")
	if result, _, _ := ole.NewProc("CoInitializeEx").Call(0, 2); int32(result) < 0 {
		return "", false
	}
	defer ole.NewProc("CoUninitialize").Call()
	shell := syscall.NewLazyDLL("shell32.dll")
	title, _ := syscall.UTF16PtrFromString("請選擇既有設計資料夾或用於下載的空資料夾")
	var displayName, folder [syscall.MAX_PATH]uint16
	info := struct {
		Owner, Root        uintptr
		DisplayName, Title *uint16
		Flags              uint32
		Callback, Param    uintptr
		Image              int32
	}{DisplayName: &displayName[0], Title: title, Flags: 0x41}
	result, _, _ := shell.NewProc("SHBrowseForFolderW").Call(uintptr(unsafe.Pointer(&info)))
	if result == 0 {
		return "", false
	}
	defer ole.NewProc("CoTaskMemFree").Call(result)
	if ok, _, _ := shell.NewProc("SHGetPathFromIDListW").Call(result, uintptr(unsafe.Pointer(&folder[0]))); ok == 0 {
		return "", false
	}
	return syscall.UTF16ToString(folder[:]), true
}

func closeWindow() {}

const singleWindow = false
const closePoll = 5 * time.Second
const closeGrace = 15 * time.Second

var projectLock *os.File

func lockProject() bool {
	filename := statePath(root) + ".lock"
	if err := os.MkdirAll(filepath.Dir(filename), 0o700); err != nil {
		fail(err.Error())
		return false
	}
	f, err := os.OpenFile(filename, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		fail(err.Error())
		return false
	}
	var offset syscall.Overlapped
	lock := syscall.NewLazyDLL("kernel32.dll").NewProc("LockFileEx")
	if ok, _, _ := lock.Call(f.Fd(), 3, 0, 1, 0, uintptr(unsafe.Pointer(&offset))); ok == 0 {
		f.Close()
		return false
	}
	projectLock = f // 作業系統在程序結束時釋放鎖。
	return true
}

func nativeWindowActive() bool { return false }

// hideConsole：執行 Python 時不跳出命令列視窗。
func hideConsole(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
}
