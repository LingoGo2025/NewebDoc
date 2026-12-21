package main

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strings"
)

const collabFormat = 1

var (
	collabIDPattern   = regexp.MustCompile(`^[a-f0-9]{32}$`)
	collabHashPattern = regexp.MustCompile(`^[a-f0-9]{64}$`)
	collabRepoPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+$`)
)

type collabInvite struct {
	Format  int    `json:"format"`
	Repo    string `json:"repo"`
	Project string `json:"project"`
	Key     []byte `json:"key"`
}

func collabID() string {
	return hex.EncodeToString(randomBytes(16))
}

func randomBytes(size int) []byte {
	data := make([]byte, size)
	if _, err := rand.Read(data); err != nil {
		panic("random source unavailable")
	}
	return data
}

func collabHash(data []byte) string {
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

func parseCollabRepo(value string) (string, error) {
	value = strings.TrimSpace(value)
	value = strings.TrimPrefix(value, "https://github.com/")
	value = strings.TrimSuffix(strings.TrimSuffix(value, "/"), ".git")
	if !collabRepoPattern.MatchString(value) || strings.HasSuffix(value, "/.") || strings.HasSuffix(value, "/..") {
		return "", errors.New("請輸入 GitHub 私有儲存庫，例如 owner/repo")
	}
	return strings.ToLower(value), nil
}

func (i collabInvite) encode() string {
	body, _ := json.Marshal(i)
	return "SSK1-" + base64.RawURLEncoding.EncodeToString(body)
}

func decodeCollabInvite(value string) (collabInvite, error) {
	var invite collabInvite
	value = strings.TrimSpace(value)
	if len(value) > 1000 || !strings.HasPrefix(value, "SSK1-") {
		return invite, errors.New("專案加入碼格式不符")
	}
	body, err := base64.RawURLEncoding.DecodeString(strings.TrimPrefix(value, "SSK1-"))
	if err != nil || json.Unmarshal(body, &invite) != nil || invite.Format != collabFormat ||
		!collabIDPattern.MatchString(invite.Project) || len(invite.Key) != 32 {
		return collabInvite{}, errors.New("專案加入碼不完整")
	}
	repo, err := parseCollabRepo(invite.Repo)
	if err != nil || repo != invite.Repo {
		return collabInvite{}, errors.New("專案加入碼的儲存庫不正確")
	}
	return invite, nil
}

func (i collabInvite) objectPath(id string) string { return "objects/" + id[:2] + "/" + id }

func (i collabInvite) cloudPath(name string) string { return "projects/" + i.Project + "/" + name }

func (i collabInvite) crypt() (cipher.AEAD, error) {
	block, err := aes.NewCipher(i.Key)
	if err != nil {
		return nil, err
	}
	return cipher.NewGCMWithRandomNonce(block)
}

func (i collabInvite) seal(name string, data []byte) ([]byte, error) {
	aead, err := i.crypt()
	if err != nil {
		return nil, err
	}
	return aead.Seal(nil, nil, data, []byte(i.Repo+"/"+i.cloudPath(name))), nil
}

func (i collabInvite) open(name string, data []byte) ([]byte, error) {
	aead, err := i.crypt()
	if err != nil {
		return nil, err
	}
	plain, err := aead.Open(nil, nil, data, []byte(i.Repo+"/"+i.cloudPath(name)))
	if err != nil {
		return nil, fmt.Errorf("加密資料驗證失敗，請確認專案加入碼與資料版本")
	}
	return plain, nil
}
