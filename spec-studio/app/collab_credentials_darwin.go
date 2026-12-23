package main

import (
	"errors"
	"os/exec"
	"strings"
)

func storeCollabCredential(account, secret string) error {
	helper, err := darwinWindowHelper()
	if err != nil {
		return err
	}
	command := exec.Command(helper, "--collab-credential", "store", account)
	command.Stdin = strings.NewReader(secret)
	if err := command.Run(); err != nil {
		return errors.New("無法寫入 macOS 鑰匙圈")
	}
	return nil
}

func loadCollabCredential(account string) (string, error) {
	helper, err := darwinWindowHelper()
	if err != nil {
		return "", err
	}
	data, err := exec.Command(helper, "--collab-credential", "load", account).Output()
	if err != nil {
		return "", errors.New("無法讀取 macOS 鑰匙圈內的協作憑證，請重新貼上")
	}
	return string(data), nil
}
