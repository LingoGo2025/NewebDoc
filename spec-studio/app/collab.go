package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
)

const (
	collabCurrent = "current"
	collabInbox   = "inbox"
)

type collabVersion struct {
	ID        string                  `json:"id"`
	Parent    string                  `json:"parent,omitempty"`
	Author    string                  `json:"author"`
	At        time.Time               `json:"at"`
	Note      string                  `json:"note,omitempty"`
	Round     string                  `json:"round,omitempty"`
	Proposals []string                `json:"proposals,omitempty"`
	Review    []collabReview          `json:"review,omitempty"`
	Handled   map[string]collabReview `json:"handled,omitempty"`
	Files     map[string]collabFile   `json:"files"`
}

type collabReview struct {
	Proposal string `json:"proposal"`
	Status   string `json:"status"`
	Result   string `json:"result"`
}

type collabChange struct {
	Path   string     `json:"path"`
	Before collabFile `json:"before"`
	After  collabFile `json:"after"`
}

// 0.80 以前的協作會先上傳提案再審閱；目前只讀取既有提案，把裡面的補充與設計稿帶進同步。
type collabProposal struct {
	ID      string         `json:"id"`
	Version string         `json:"version"`
	Author  string         `json:"author"`
	Device  string         `json:"device"`
	At      time.Time      `json:"at"`
	Note    string         `json:"note"`
	Changes []collabChange `json:"changes"`
}

type collabSession struct {
	root   *os.Root
	state  collabState
	invite collabInvite
	remote collabRemote
	device string
}

func (s *collabSession) save() error { return writeCollabJSON(s.root, collabStateFile, s.state) }

func (s *collabSession) read(ctx context.Context, head, name string) ([]byte, error) {
	data, err := s.remote.read(ctx, head, s.invite.cloudPath(name))
	if err != nil {
		return nil, err
	}
	return s.invite.open(name, data)
}

func (s *collabSession) readJSON(ctx context.Context, head, name string, dst any) error {
	data, err := s.read(ctx, head, name)
	if err != nil {
		return err
	}
	return json.Unmarshal(data, dst)
}

func (s *collabSession) put(writes map[string]func() ([]byte, error), name string, content func() ([]byte, error)) {
	writes[s.invite.cloudPath(name)] = func() ([]byte, error) {
		data, err := content()
		if err != nil {
			return nil, err
		}
		return s.invite.seal(name, data)
	}
}

func (s *collabSession) putJSON(writes map[string]func() ([]byte, error), name string, value any) {
	s.put(writes, name, func() ([]byte, error) { return json.Marshal(value) })
}

func validCollabFile(file collabFile) bool {
	return collabIDPattern.MatchString(file.Object) && collabHashPattern.MatchString(file.Hash) && file.Size >= 0 && file.Size <= maxCollabFile
}

func (s *collabSession) current(ctx context.Context, head string) (collabVersion, error) {
	var version collabVersion
	err := s.readJSON(ctx, head, collabCurrent, &version)
	if err != nil {
		return version, err
	}
	dropPersonalFiles(version.Files)
	return version, validateCollabVersion(version)
}

func validateCollabVersion(version collabVersion) error {
	if !collabIDPattern.MatchString(version.ID) || version.Files["index.html"].Object == "" || version.Files["project.json"].Object == "" {
		return errors.New("線上專案的檔案清單不完整")
	}
	names := map[string]bool{}
	for name, file := range version.Files {
		key := strings.ToLower(name)
		if names[key] || !shareCollabFile(name, true) || !validCollabFile(file) {
			return errors.New("線上專案包含無效的檔案項目")
		}
		names[key] = true
	}
	return nil
}

func (s *collabSession) file(ctx context.Context, head string, entry collabFile) ([]byte, error) {
	if !validCollabFile(entry) {
		return nil, errors.New("檔案版本資料無效")
	}
	data, err := s.read(ctx, head, s.invite.objectPath(entry.Object))
	if err != nil {
		return nil, err
	}
	if collabHash(data) != entry.Hash || len(data) != entry.Size {
		return nil, errors.New("檔案比對失敗，請重新下載")
	}
	return data, nil
}

func (s *collabSession) localObject(name string, entry collabFile) func() ([]byte, error) {
	return func() ([]byte, error) {
		data, err := collabLocalBytes(s.root, name)
		if err != nil {
			return nil, err
		}
		if collabHash(data) != entry.Hash || len(data) != entry.Size {
			return nil, fmt.Errorf("同步時本機檔案又有變動，請再同步一次：%s", name)
		}
		return data, nil
	}
}

func collabDigest(value any) string {
	data, _ := json.Marshal(value)
	return collabHash(data)
}

func stringSet(values []string) map[string]bool {
	set := make(map[string]bool, len(values))
	for _, value := range values {
		set[value] = true
	}
	return set
}

func collabDevice() (string, error) {
	config, err := os.UserConfigDir()
	if err != nil {
		return "", err
	}
	dir := filepath.Join(config, "spec-studio")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return "", err
	}
	device := filepath.Join(dir, "collaboration-device")
	value, err := os.ReadFile(device)
	if err == nil && collabIDPattern.MatchString(string(value)) {
		return string(value), nil
	}
	if err != nil && !errors.Is(err, fs.ErrNotExist) {
		return "", err
	}
	id := collabID()
	f, err := os.OpenFile(device, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o600)
	if err != nil {
		if errors.Is(err, fs.ErrExist) {
			value, err := os.ReadFile(device)
			if err == nil && collabIDPattern.MatchString(string(value)) {
				return string(value), nil
			}
		}
		return "", errors.New("無法保存裝置識別碼")
	}
	_, err = f.WriteString(id)
	return id, errors.Join(err, f.Close())
}

func (s *collabSession) inbox(ctx context.Context, head string) ([]string, error) {
	var ids []string
	err := s.readJSON(ctx, head, collabInbox, &ids)
	if errors.Is(err, errCollabMissing) {
		return []string{}, nil
	}
	seen := map[string]bool{}
	for _, id := range ids {
		if !collabIDPattern.MatchString(id) || seen[id] {
			return nil, errors.New("提案清單內容無效")
		}
		seen[id] = true
	}
	return ids, err
}

func (s *collabSession) readProposal(ctx context.Context, head, id string) (collabProposal, error) {
	var p collabProposal
	err := s.readJSON(ctx, head, "proposals/"+id, &p)
	if err != nil {
		return p, err
	}
	if p.ID != id || !collabIDPattern.MatchString(p.Version) || len(p.Changes) == 0 {
		return p, errors.New("提案資料無效")
	}
	seen := map[string]bool{}
	for _, c := range p.Changes {
		key := strings.ToLower(c.Path)
		if seen[key] || !proposalCollabFile(c.Path, true) ||
			(c.Before.Object != "" && !validCollabFile(c.Before)) ||
			(c.After.Object != "" && !validCollabFile(c.After)) ||
			(c.Before.Object == "" && c.After.Object == "") {
			return p, errors.New("提案包含無效的檔案")
		}
		seen[key] = true
	}
	return p, nil
}

func (s *collabSession) downloadedProposals() ([]collabProposal, error) {
	proposals := []collabProposal{}
	entries, err := fs.ReadDir(s.root.FS(), collabLocal+"/proposals")
	if errors.Is(err, fs.ErrNotExist) {
		return proposals, nil
	}
	if err != nil {
		return nil, err
	}
	for _, entry := range entries {
		if !entry.IsDir() || !collabIDPattern.MatchString(entry.Name()) {
			continue
		}
		var p collabProposal
		err := readCollabJSON(s.root, collabLocal+"/proposals/"+entry.Name()+"/proposal.json", &p)
		if err != nil {
			return nil, err
		}
		proposals = append(proposals, p)
	}
	sort.Slice(proposals, func(i, j int) bool { return proposals[i].At.Before(proposals[j].At) })
	return proposals, nil
}

func (s *collabSession) downloadProposalsAt(ctx context.Context, head string) ([]collabProposal, error) {
	ids, err := s.inbox(ctx, head)
	if err != nil {
		return nil, err
	}
	for i, id := range ids {
		reportCollabTransfer(ctx, "讀取舊版提案", i, len(ids))
		dir := collabLocal + "/proposals/" + id
		if _, err := s.root.Stat(dir + "/proposal.json"); err == nil {
			continue
		}
		proposal, err := s.readProposal(ctx, head, id)
		if err != nil {
			return nil, err
		}
		stage := collabLocal + "/incoming-" + id
		err = func() error {
			defer s.root.RemoveAll(stage)
			for _, change := range proposal.Changes {
				for kind, file := range map[string]collabFile{"before": change.Before, "after": change.After} {
					if file.Object == "" {
						continue
					}
					data, err := s.file(ctx, head, file)
					if err != nil {
						return err
					}
					if err := collabWrite(s.root, stage+"/"+kind+"/"+change.Path, data, 0o600); err != nil {
						return err
					}
				}
			}
			if err := writeCollabJSON(s.root, stage+"/proposal.json", proposal); err != nil {
				return err
			}
			if err := s.root.MkdirAll(path.Dir(dir), 0o700); err != nil {
				return err
			}
			return s.root.Rename(stage, dir)
		}()
		if err != nil {
			return nil, err
		}
	}
	reportCollabTransfer(ctx, "讀取舊版提案", len(ids), len(ids))
	return s.downloadedProposals()
}

var sectionHeading = regexp.MustCompile(`(?m)^#{1,3}[ 	]+[^
]+`)
var pageHeading = regexp.MustCompile(`^###[ 	]+([A-Z]+[0-9]+)[ 	]*[｜|]`)

func previewPageDigests(data []byte) map[string]string {
	pages := map[string]string{}
	headings := sectionHeading.FindAllIndex(data, -1)
	for i, bounds := range headings {
		if match := pageHeading.FindSubmatch(data[bounds[0]:bounds[1]]); match != nil {
			end := len(data)
			if i+1 < len(headings) {
				end = headings[i+1][0]
			}
			pages[string(match[1])] = collabHash(bytes.TrimSpace(data[bounds[0]:end]))
		}
	}
	return pages
}
