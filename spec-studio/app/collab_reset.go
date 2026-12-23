package main

import (
	"context"
	"errors"
	"io/fs"
	"os"
	"path"
	"slices"
)

const collabResetFile = collabLocal + "/reset.json"

func (s *collabSession) isCreatorDevice() bool {
	if s.state.CreatorDevice == "" {
		return false
	}
	device := s.device
	if device == "" {
		device, _ = collabDevice()
	}
	return device == s.state.CreatorDevice
}

func (s *collabSession) resetCollaboration(ctx context.Context, project, confirmation string) (any, error) {
	if !collabIDPattern.MatchString(project) || project != s.state.Project {
		return nil, errors.New("協作專案已變更，請重新開啟設定")
	}
	if !s.isCreatorDevice() {
		if confirmation != "斷開連線" {
			return nil, errors.New("請輸入「斷開連線」")
		}
		if err := clearCollabDirectory(s.root, path.Base(collabStateFile)); err != nil {
			return nil, err
		}
		if err := s.root.Remove(collabStateFile); err != nil {
			return nil, err
		}
		return map[string]bool{"disconnected": true}, nil
	}
	if confirmation != "重設專案協作" {
		return nil, errors.New("請輸入「重設專案協作」")
	}
	if err := s.connect(ctx, ""); err != nil {
		return nil, err
	}
	return s.resetCreator(ctx, loadCollabCredential, storeCollabCredential)
}

type collabProjectRemover interface {
	removeProject(context.Context, string) error
}

func (s *collabSession) resetCreator(ctx context.Context, load func(string) (string, error), store func(string, string) error) (any, error) {
	remote, ok := s.remote.(collabProjectRemover)
	if !ok {
		return nil, errors.New("目前的協作來源無法重設")
	}
	account := collabAccount("reset", s.state.Project)
	next := s.invite
	var started bool
	err := readCollabJSON(s.root, collabResetFile, &started)
	switch {
	case errors.Is(err, fs.ErrNotExist):
		next.Key = randomBytes(32)
		if err := store(account, next.encode()); err != nil {
			return nil, err
		}
		if err := writeCollabJSON(s.root, collabResetFile, true); err != nil {
			return nil, err
		}
	case err != nil:
		return nil, err
	default:
		code, err := load(account)
		if err != nil {
			return nil, err
		}
		next, err = decodeCollabInvite(code)
		if err != nil || !started || next.Project != s.state.Project || next.Repo != s.state.Repo {
			return nil, errors.New("無法接續先前的專案協作重設")
		}
	}
	reportCollabTransfer(ctx, "移除 GitHub 上的專案資料", 0, 0)
	if err := remote.removeProject(ctx, s.state.Project); err != nil {
		return nil, err
	}
	if err := store(collabAccount("project", s.state.Project), next.encode()); err != nil {
		return nil, err
	}
	reportCollabTransfer(ctx, "清除本機同步紀錄", 0, 0)
	if err := clearCollabDirectory(s.root, path.Base(collabResetFile), path.Base(collabStateFile)); err != nil {
		return nil, err
	}
	s.state = collabState{Project: s.state.Project, Repo: s.state.Repo, Author: s.state.Author, Refs: s.state.Refs,
		CreatorDevice: s.state.CreatorDevice, NewProject: true, Base: map[string]collabFile{}}
	if err := s.save(); err != nil {
		return nil, err
	}
	if err := s.root.Remove(collabResetFile); err != nil {
		return nil, err
	}
	return map[string]bool{"reset": true}, nil
}

func clearCollabDirectory(root *os.Root, keep ...string) error {
	entries, err := fs.ReadDir(root.FS(), collabLocal)
	if err != nil {
		return err
	}
	for _, entry := range entries {
		if slices.Contains(keep, entry.Name()) {
			continue
		}
		if err := root.RemoveAll(collabLocal + "/" + entry.Name()); err != nil {
			return err
		}
	}
	return nil
}
