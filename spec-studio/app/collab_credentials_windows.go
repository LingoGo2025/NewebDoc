package main

import (
	"errors"
	"syscall"
	"unsafe"
)

var (
	collabAdvapi    = syscall.NewLazyDLL("advapi32.dll")
	collabCredWrite = collabAdvapi.NewProc("CredWriteW")
	collabCredRead  = collabAdvapi.NewProc("CredReadW")
	collabCredFree  = collabAdvapi.NewProc("CredFree")
)

type windowsCollabCredential struct {
	Flags, Type             uint32
	Target, Comment         *uint16
	LastWritten             syscall.Filetime
	Size                    uint32
	Blob                    *byte
	Persist, AttributeCount uint32
	Attributes              uintptr
	Alias, User             *uint16
}

func storeCollabCredential(account, secret string) error {
	target, _ := syscall.UTF16PtrFromString("spec-studio/collaboration/" + account)
	data := []byte(secret)
	credential := windowsCollabCredential{Type: 1, Target: target, Persist: 2, Size: uint32(len(data)), Blob: &data[0]}
	if r, _, _ := collabCredWrite.Call(uintptr(unsafe.Pointer(&credential)), 0); r == 0 {
		return errors.New("無法寫入 Windows 認證管理員")
	}
	return nil
}

func loadCollabCredential(account string) (string, error) {
	target, _ := syscall.UTF16PtrFromString("spec-studio/collaboration/" + account)
	var credential *windowsCollabCredential
	if r, _, _ := collabCredRead.Call(uintptr(unsafe.Pointer(target)), 1, 0, uintptr(unsafe.Pointer(&credential))); r == 0 {
		return "", errors.New("無法讀取 Windows 協作憑證，請重新貼上")
	}
	defer collabCredFree.Call(uintptr(unsafe.Pointer(credential)))
	return string(unsafe.Slice(credential.Blob, credential.Size)), nil
}
