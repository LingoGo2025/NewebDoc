package main

import (
	"archive/zip"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
)

const collabJoinFile = collabLocal + "/join-package.json"

var collabLauncherNames = []string{"開啟設計文件_Mac.app", "開啟設計文件_Win.exe"}

type collabJoinPackage struct {
	Name       string `json:"name"`
	Invite     string `json:"invite"`
	Credential string `json:"credential"`
	Snapshot   []byte `json:"snapshot"`
}

type collabJoinResult struct {
	Version    string         `json:"version"`
	Downloaded int            `json:"downloaded"`
	Conflicts  []fileConflict `json:"conflicts"`
	Cleanup    bool           `json:"cleanup"`
	Items      itemDownload   `json:"items"`
	ItemsError string         `json:"itemsError,omitempty"`
}

func pendingCollabPackage(root *os.Root) bool {
	info, err := root.Lstat(collabJoinFile)
	return err == nil && info.Mode().IsRegular()
}

func readCollabPackage(root *os.Root) (collabJoinPackage, error) {
	var bundle collabJoinPackage
	if !pendingCollabPackage(root) {
		return bundle, errors.New("找不到加入包設定")
	}
	if err := readCollabJSON(root, collabJoinFile, &bundle); err != nil || strings.TrimSpace(bundle.Name) == "" || len([]rune(bundle.Name)) > 120 {
		return bundle, errors.New("加入包設定無效，請重新解壓縮")
	}
	return bundle, nil
}

func (p collabJoinPackage) seed() (collabInvite, collabVersion, error) {
	var version collabVersion
	invite, err := decodeCollabInvite(p.Invite)
	if err != nil {
		return invite, version, err
	}
	if !validCollabToken(p.Credential) {
		return invite, version, errors.New("加入包缺少有效的 GitHub token")
	}
	data, err := invite.open("join-package", p.Snapshot)
	if err != nil || json.Unmarshal(data, &version) != nil {
		return invite, version, errors.New("加入包的版本清單無法驗證，請發起人重新匯出")
	}
	dropPersonalFiles(version.Files)
	return invite, version, validateCollabVersion(version)
}

func (s *collabSession) joinPackage(ctx context.Context, name string) (collabJoinResult, error) {
	var result collabJoinResult
	if s.state.Project != "" {
		return result, errors.New("這個工作區已加入協作")
	}
	name = strings.TrimSpace(name)
	if name == "" || len([]rune(name)) > 80 {
		return result, errors.New("請填寫 80 字以內的顯示姓名")
	}
	bundle, err := readCollabPackage(s.root)
	if err != nil {
		return result, err
	}
	invite, resultVersion, err := bundle.seed()
	if err != nil {
		return result, err
	}
	s.invite = invite
	s.remote, err = newCollabGitHub(ctx, invite.Repo, bundle.Credential)
	if err != nil {
		return result, err
	}
	if err := storeCollabCredential(collabAccount("github", s.invite.Repo), bundle.Credential); err != nil {
		return result, err
	}
	if err := storeCollabCredential(collabAccount("project", s.invite.Project), bundle.Invite); err != nil {
		return result, err
	}
	result, err = s.syncPackage(ctx, name, resultVersion)
	if err == nil {
		result.Cleanup = s.root.Remove(collabJoinFile) == nil
		if items, syncErr := s.downloadItems(ctx, nil); syncErr != nil {
			result.ItemsError = syncErr.Error()
		} else {
			result.Items = items
		}
	}
	return result, err
}

func (s *collabSession) syncPackage(ctx context.Context, name string, seed collabVersion) (collabJoinResult, error) {
	s.state.Project, s.state.Repo, s.state.Author = s.invite.Project, s.invite.Repo, name
	s.state.Version, s.state.Base = seed.ID, seed.Files
	for file := range seed.Files {
		if strings.HasPrefix(file, "參考資料/") {
			s.state.Refs = true
			break
		}
	}
	pulled, err := s.pull(ctx, nil)
	if err != nil {
		return collabJoinResult{}, err
	}
	return collabJoinResult{Version: pulled.Version, Downloaded: pulled.Count + pulled.Merged, Conflicts: pulled.Conflicts}, nil
}

func zipCollabFile(archive *zip.Writer, name string, mode fs.FileMode, data io.Reader) error {
	header := &zip.FileHeader{Name: name, Method: zip.Deflate}
	header.SetMode(mode)
	entry, err := archive.CreateHeader(header)
	if err != nil {
		return err
	}
	_, err = io.Copy(entry, data)
	return err
}

func zipCollabLaunchers(archive *zip.Writer, source, folder string) error {
	for _, name := range collabLauncherNames {
		err := fs.WalkDir(os.DirFS(source), name, func(relative string, entry fs.DirEntry, err error) error {
			if err != nil {
				return err
			}
			if entry.IsDir() {
				return nil
			}
			info, err := entry.Info()
			if err != nil || !info.Mode().IsRegular() {
				return errors.New("加入包的 App 檔案無效")
			}
			file, err := os.Open(filepath.Join(source, filepath.FromSlash(relative)))
			if err != nil {
				return err
			}
			defer file.Close()
			return zipCollabFile(archive, path.Join(folder, relative), info.Mode().Perm(), file)
		})
		if err != nil {
			return fmt.Errorf("無法附上 %s，請從包含 Mac 與 Windows App 的試用版匯出：%w", name, err)
		}
	}
	return nil
}

func (s *collabSession) writePackage(ctx context.Context, archive *zip.Writer, launchers, name, head string, version collabVersion, credential string) error {
	project := projectName(s.root.Name())
	if project == "" {
		project = name
	}
	workspace := namedWorkspace(project)
	reportCollabTransfer(ctx, "建立加入包", 0, 0)
	if err := zipCollabLaunchers(archive, launchers, name); err != nil {
		return err
	}
	tools, err := inventoryCollabFiles(s.root, false, func(file string, refs bool) bool {
		return isCollabTool(file) && shareCollabFile(file, refs)
	})
	if err != nil {
		return err
	}
	version.Files = collabDataFiles(version.Files)
	files := make([]string, 0, len(version.Files))
	for file := range version.Files {
		files = append(files, file)
	}
	sort.Strings(files)
	for index, file := range files {
		entry := version.Files[file]
		data, err := s.localObject(file, entry)()
		if err != nil {
			data, err = s.file(ctx, head, entry)
		}
		if err != nil {
			return fmt.Errorf("無法取得專案檔案 %s：%w", file, err)
		}
		if err := zipCollabFile(archive, path.Join(name, workspace, file), 0o600, bytes.NewReader(data)); err != nil {
			return err
		}
		reportCollabTransfer(ctx, "建立加入包", index+1, len(files))
	}
	toolsList := make([]string, 0, len(tools))
	for file := range tools {
		toolsList = append(toolsList, file)
	}
	sort.Strings(toolsList)
	for index, file := range toolsList {
		data, err := s.localObject(file, tools[file])()
		if err != nil {
			return fmt.Errorf("無法附上本機工具 %s：%w", file, err)
		}
		if err := zipCollabFile(archive, path.Join(name, workspace, file), 0o600, bytes.NewReader(data)); err != nil {
			return err
		}
		reportCollabTransfer(ctx, "加入本機工具與 Skill", index+1, len(toolsList))
	}
	manifest, err := json.Marshal(version)
	if err != nil {
		return err
	}
	seed, err := s.invite.seal("join-package", manifest)
	if err != nil {
		return err
	}
	config, err := json.Marshal(collabJoinPackage{Name: name, Invite: s.invite.encode(), Credential: credential, Snapshot: seed})
	if err != nil {
		return err
	}
	return zipCollabFile(archive, path.Join(name, workspace, collabJoinFile), 0o600, bytes.NewReader(config))
}

func (s *collabSession) exportPackage(ctx context.Context) (string, error) {
	credential, err := loadCollabCredential(collabAccount("github", s.state.Repo))
	if err != nil {
		return "", err
	}
	if err := s.connect(ctx, credential); err != nil {
		return "", err
	}
	head, err := s.remote.head(ctx)
	if err != nil {
		return "", err
	}
	version, err := s.current(ctx, head)
	if err != nil {
		return "", err
	}
	source := filepath.Dir(s.root.Name())
	name := filepath.Base(source)
	if !safeCollabPath(name) || strings.HasPrefix(name, ".") || len([]rune(name)) > 120 {
		name = "spec-studio"
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return "", err
	}
	destination := filepath.Join(home, "Downloads")
	if err := os.MkdirAll(destination, 0o700); err != nil {
		return "", err
	}
	file, err := os.CreateTemp(destination, ".spec-studio-join-*")
	if err != nil {
		return "", err
	}
	defer os.Remove(file.Name())
	archive := zip.NewWriter(file)
	writeErr := s.writePackage(ctx, archive, source, name, head, version, credential)
	if err := errors.Join(writeErr, archive.Close(), file.Close()); err != nil {
		return "", err
	}
	output := filepath.Join(destination, fmt.Sprintf("%s_加入包_%s_%s.zip", name, version.ID[:8], collabID()[:8]))
	return output, os.Rename(file.Name(), output)
}
