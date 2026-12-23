package main

import (
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
)

// detach：在背景啟動服務（自己的子程序，脫離這次雙擊），本程序隨即結束。
func detach(dir string) bool {
	exe, err := os.Executable()
	if err != nil {
		return false
	}
	cmd := exec.Command(exe, "--serve", dir)
	cmd.SysProcAttr = &syscall.SysProcAttr{Setsid: true}
	if err := cmd.Start(); err != nil {
		log.Print("背景啟動失敗，改在本程序執行：", err)
		return false
	}
	return true
}

// 原生視窗結束時結束服務並釋放專案鎖。
var windowProcess struct {
	sync.Mutex
	cmd     *exec.Cmd
	done    chan struct{}
	closing bool
}

func darwinWindowHelper() (string, error) {
	exe, err := os.Executable()
	if err != nil {
		return "", err
	}
	return filepath.Join(filepath.Dir(exe), "..", "Helpers", "開啟設計文件.app", "Contents", "MacOS", "document-window"), nil
}

func openWindow(url string) {
	windowProcess.Lock()
	defer windowProcess.Unlock()
	if windowProcess.closing || windowProcess.cmd != nil {
		return
	}
	helper, err := darwinWindowHelper()
	if err != nil {
		log.Print(err)
		go quit(1)
		return
	}
	cmd := exec.Command(helper, url)
	cmd.Stderr = log.Writer()
	if err := cmd.Start(); err != nil {
		log.Print("無法啟動 Mac 視窗：", err)
		alert("開啟設計文件", "無法啟動視窗，請確認 macOS 版本為 11.3 或更新版本。")
		go quit(1)
		return
	}
	done := make(chan struct{})
	windowProcess.cmd, windowProcess.done = cmd, done
	go func() {
		err := cmd.Wait()
		close(done)
		if err != nil {
			log.Print("Mac 視窗結束：", err)
		}
		quit(0)
	}()
}

func closeWindow() {
	windowProcess.Lock()
	defer windowProcess.Unlock()
	windowProcess.closing = true
	if windowProcess.cmd == nil {
		return
	}
	select {
	case <-windowProcess.done:
	default:
		windowProcess.cmd.Process.Kill()
		<-windowProcess.done
	}
}

func nativeWindowActive() bool {
	windowProcess.Lock()
	defer windowProcess.Unlock()
	return windowProcess.cmd != nil
}

func applescript(s string) string {
	return `"` + strings.NewReplacer(`\`, `\\`, `"`, `\"`).Replace(s) + `"`
}

func alert(title, msg string) {
	exec.Command("osascript", "-e", "display dialog "+applescript(msg)+" with title "+applescript(title)+
		` buttons {"好"} default button 1 with icon caution`).Run()
}

// chooseFolder：.app 被系統移到隔離位置（從網路下載、還沒搬動過）時找不到專案，請使用者選。
func chooseFolder() (string, bool) {
	out, err := exec.Command("osascript", "-e",
		`POSIX path of (choose folder with prompt "請選名稱包含專案名稱的 AI 工作區，或包含該工作區的專案資料夾")`).Output()
	if err != nil {
		return "", false
	}
	return strings.TrimRight(strings.TrimSpace(string(out)), "/"), true
}

const singleWindow = true
const closePoll = 50 * time.Millisecond
const closeGrace = 250 * time.Millisecond

// 鎖由服務行程持有，行程結束時由系統釋放。關閉期間重開時可等候行程清理。
var projectLock *os.File

func lockProject() bool {
	path := statePath(root) + ".lock"
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		fail(err.Error())
	}
	file, err := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		fail(err.Error())
	}
	deadline := time.Now().Add(3 * time.Second)
	for {
		err = syscall.Flock(int(file.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
		if err == nil {
			projectLock = file
			return true
		}
		if err != syscall.EWOULDBLOCK || time.Now().After(deadline) {
			file.Close()
			return false
		}
		time.Sleep(50 * time.Millisecond)
	}
}

func hideConsole(*exec.Cmd) {}
