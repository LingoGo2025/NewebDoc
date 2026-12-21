package main

import (
	"context"
	"errors"
	"io/fs"
)

const collabRotation = collabLocal + "/rotation.json"

func (s *collabSession) migrateOutbox(next collabInvite) error {
	var pending collabProposal
	if err := readCollabJSON(s.root, collabOutbox+"/proposal.json", &pending); errors.Is(err, fs.ErrNotExist) {
		return nil
	} else if err != nil {
		return err
	}
	for _, change := range pending.Changes {
		if change.After.Object == "" {
			continue
		}
		if !validCollabFile(change.After) {
			return errors.New("待上傳提案的檔案清單有誤")
		}
		file := collabOutbox + "/" + change.After.Object
		data, err := s.root.ReadFile(file)
		if err != nil {
			return err
		}
		name := next.objectPath(change.After.Object)
		if _, err := next.open(name, data); err == nil {
			continue
		} // 重試時已更新的檔案可沿用。
		plain, err := s.invite.open(name, data)
		if err != nil {
			return err
		}
		sealed, err := next.seal(name, plain)
		if err != nil {
			return err
		}
		if err := collabWrite(s.root, file, sealed, 0o600); err != nil {
			return err
		}
	}
	return nil
}

func (s *collabSession) rotateRemote(ctx context.Context, next collabInvite) (collabVersion, error) {
	head, err := s.remote.head(ctx)
	if err != nil {
		return collabVersion{}, err
	}
	replacement := *s
	replacement.invite = next
	if current, err := replacement.current(ctx, head); err == nil {
		return current, nil
	} // 線上發布已成功，接續本機憑證更新。
	old, err := s.current(ctx, head)
	if err != nil {
		return collabVersion{}, err
	}
	ids, err := s.inbox(ctx, head)
	if err != nil {
		return collabVersion{}, err
	}
	writes := map[string]func() ([]byte, error){}
	objects := map[string]collabFile{}
	reencrypt := func(entry collabFile) collabFile {
		if entry.Object == "" {
			return entry
		}
		if known, ok := objects[entry.Object]; ok {
			return known
		}
		updated := entry
		updated.Object = collabID()
		objects[entry.Object] = updated
		replacement.put(writes, next.objectPath(updated.Object), func() ([]byte, error) { return s.file(ctx, head, entry) })
		return updated
	}
	newVersion := old
	newVersion.Parent, newVersion.ID = old.ID, collabID()
	newVersion.Author = s.state.Author
	newVersion.Note = "專案金鑰更新"
	newVersion.Files = map[string]collabFile{}
	for name, file := range old.Files {
		newVersion.Files[name] = reencrypt(file)
	}
	for _, id := range ids {
		proposal, err := s.readProposal(ctx, head, id)
		if err != nil {
			return collabVersion{}, err
		}
		for i, change := range proposal.Changes {
			proposal.Changes[i].Before = reencrypt(change.Before)
			proposal.Changes[i].After = reencrypt(change.After)
		}
		replacement.putJSON(writes, "proposals/"+id, proposal)
	}
	items, err := s.sharedItems(ctx, head)
	if err != nil {
		return collabVersion{}, err
	}
	if len(items) != 0 {
		for key, item := range items {
			item.Image = reencrypt(item.Image)
			items[key] = item
		}
		replacement.putJSON(writes, sharedItemsPath, items)
	}
	replacement.putJSON(writes, collabInbox, ids)
	replacement.putJSON(writes, collabCurrent, newVersion)
	replacement.putJSON(writes, "versions/"+newVersion.ID, newVersion)
	if err := s.remote.commit(ctx, head, writes); err != nil {
		latest, checkErr := s.remote.head(ctx)
		if checkErr != nil {
			return collabVersion{}, err
		}
		current, checkErr := replacement.current(ctx, latest)
		if checkErr != nil {
			return collabVersion{}, err
		}
		return current, nil
	}
	return newVersion, nil
}

func (s *collabSession) rotateKey(ctx context.Context) (any, error) {
	if s.state.Version == "" {
		return nil, errors.New("請先發布或下載一個正式版")
	}
	var exists bool
	if err := readCollabJSON(s.root, collabRotation, &exists); err != nil && !errors.Is(err, fs.ErrNotExist) {
		return nil, err
	}
	credential := collabAccount("rotation", s.state.Project)
	var next collabInvite
	if exists {
		code, err := loadCollabCredential(credential)
		if err != nil {
			return nil, err
		}
		next, err = decodeCollabInvite(code)
		if err != nil || next.Project != s.state.Project || next.Repo != s.state.Repo {
			return nil, errors.New("無法接續先前的金鑰更換")
		}
	} else {
		next = s.invite
		next.Key = randomBytes(32)
		if err := storeCollabCredential(credential, next.encode()); err != nil {
			return nil, err
		}
		if err := writeCollabJSON(s.root, collabRotation, true); err != nil {
			return nil, err
		}
	}
	version, err := s.rotateRemote(ctx, next)
	if err != nil {
		return nil, err
	}
	if err := s.migrateOutbox(next); err != nil {
		return nil, err
	}
	if err := storeCollabCredential(collabAccount("project", s.state.Project), next.encode()); err != nil {
		return nil, err
	}
	// Do not advance the local baseline here. Other files may have been published before rotation.
	if err := s.root.Remove(collabRotation); err != nil {
		return nil, err
	}
	return map[string]string{"invite": next.encode(), "version": version.ID}, nil
}
