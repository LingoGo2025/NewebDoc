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
	"slices"
	"sort"
	"strings"
	"time"
)

const sharedItemsPath = "items"
const designAssets = "assets/.designs/"

type itemOrigin struct {
	ID       string `json:"id"`
	Author   string `json:"author,omitempty"`
	External bool   `json:"external,omitempty"`
}

type sharedItem struct {
	ID          string        `json:"id"`
	Page        string        `json:"page"`
	Kind        string        `json:"kind"`
	Author      string        `json:"author"`
	Device      string        `json:"device"`
	Revision    string        `json:"revision"`
	Deleted     bool          `json:"deleted,omitempty"`
	Text        string        `json:"text,omitempty"`
	Design      *designRecord `json:"design,omitempty"`
	Image       collabFile    `json:"image,omitempty"`
	cachedImage string
}

func (i sharedItem) key() string { return i.Kind + ":" + i.Page + ":" + i.ID }

func (i sharedItem) fingerprint() string {
	if i.Deleted {
		return ""
	}
	return collabDigest([]any{i.Text, i.Design, i.Image.Hash})
}

func (i sharedItem) designPath() string { return designAssets + i.Page + "/index.json" }

func (i sharedItem) imagePath() string {
	return designAssets + i.Page + "/" + i.Design.imageName()
}

type itemTrack struct {
	Revision string `json:"revision"`
	Hash     string `json:"hash,omitempty"`
	Author   string `json:"author,omitempty"`
	Device   string `json:"device,omitempty"`
}

type itemDecision struct {
	Key      string `json:"key"`
	Revision string `json:"revision"`
	Local    string `json:"local"`
	Apply    bool   `json:"apply"`
}

type itemConflict struct {
	itemDecision
	Page        string `json:"page"`
	Kind        string `json:"kind"`
	Author      string `json:"author"`
	Here        string `json:"here"`
	There       string `json:"there"`
	Remove      bool   `json:"remove"`
	LocalImage  bool   `json:"localImage,omitempty"`
	RemoteImage bool   `json:"remoteImage,omitempty"`
}

type itemDownload struct {
	Applied   int            `json:"applied"`
	Conflicts []itemConflict `json:"conflicts"`
}

type pendingPage struct {
	Before    []string     `json:"before"`
	Notes     []string     `json:"notes"`
	From      []*string    `json:"from,omitempty"`
	FromIndex []*int       `json:"fromIndex,omitempty"`
	Collab    []itemOrigin `json:"collab,omitempty"`
	At        string       `json:"at,omitempty"`
	Revision  string       `json:"revision,omitempty"`
	Title     string       `json:"title,omitempty"`
}

type pendingDraft struct {
	Updated      string                  `json:"updated"`
	Notes        map[string]*pendingPage `json:"notes"`
	Reviews      json.RawMessage         `json:"proposalReviews,omitempty"`
	Deleted      map[string]bool         `json:"collabDeleted,omitempty"`
	SyncRevision string                  `json:"collabRevision,omitempty"`
}

func parseAssignment(data []byte, assignment string, out any) error {
	if _, body, found := bytes.Cut(data, []byte(assignment)); found {
		data = body
	}
	return json.Unmarshal(bytes.TrimSuffix(bytes.TrimSpace(data), []byte(";")), out)
}

func readItemDraft(root *os.Root) (pendingDraft, []byte, error) {
	draft := pendingDraft{Notes: map[string]*pendingPage{}}
	raw, err := collabLocalBytes(root, collabDraft)
	if errors.Is(err, fs.ErrNotExist) {
		return draft, nil, nil
	}
	if err == nil {
		err = parseAssignment(raw, "window.FILL_PENDING=", &draft)
		if draft.Notes == nil {
			draft.Notes = map[string]*pendingPage{}
		}
	}
	return draft, raw, err
}

func encodeItemDraft(draft pendingDraft) ([]byte, error) {
	data, err := json.Marshal(draft)
	if err != nil {
		return nil, err
	}
	return []byte("window.FILL_PENDING=" + string(data) + ";\n"), nil
}

func validItemPage(page string) bool {
	return len(page) > 0 && len(page) <= 160 && !strings.ContainsAny(page, "/\\\x00\r\n")
}

func legacyNoteID(device, page, text string, ordinal int) string {
	return collabDigest([]any{device, page, text, ordinal})[:32]
}

func draftItems(draft pendingDraft, device string) map[string]sharedItem {
	items := map[string]sharedItem{}
	for page, row := range draft.Notes {
		if row == nil || !validItemPage(page) {
			continue
		}
		baseline := map[string]int{}
		for _, text := range row.Before {
			baseline[text]++
		}
		ordinals := map[string]int{}
		for pos, text := range row.Notes {
			var meta itemOrigin
			if len(row.Collab) == len(row.Notes) {
				meta = row.Collab[pos]
			}
			ordinal := ordinals[text]
			ordinals[text]++
			if !collabIDPattern.MatchString(meta.ID) {
				if baseline[text] > 0 {
					baseline[text]--
					if len(row.FromIndex) != len(row.Notes) || row.FromIndex[pos] != nil {
						continue
					}
				}
				meta.ID = legacyNoteID(device, page, text, ordinal)
			}
			item := sharedItem{Kind: "note", Page: page, ID: meta.ID, Text: text}
			items[item.key()] = item
		}
	}
	return items
}

type itemWorkspace struct {
	root       *os.Root
	draft      pendingDraft
	items      map[string]sharedItem
	indexes    map[string][]designRecord
	before     map[string]collabFile
	files      map[string]func() ([]byte, error)
	draftDirty bool
}

func openItemWorkspace(root *os.Root, device string) (*itemWorkspace, error) {
	draft, raw, err := readItemDraft(root)
	if err != nil {
		return nil, fmt.Errorf("無法讀取設計者補充：%w", err)
	}
	work := &itemWorkspace{root: root, draft: draft, items: draftItems(draft, device),
		indexes: map[string][]designRecord{}, before: map[string]collabFile{}, files: map[string]func() ([]byte, error){}}
	work.remember(collabDraft, raw)
	entries, err := fs.ReadDir(root.FS(), strings.TrimSuffix(designAssets, "/"))
	if errors.Is(err, fs.ErrNotExist) {
		return work, nil
	}
	if err != nil {
		return nil, err
	}
	for _, entry := range entries {
		page := entry.Name()
		if !entry.IsDir() || !designPage.MatchString(page) {
			continue
		}
		name := designAssets + page + "/index.json"
		body, err := collabLocalBytes(root, name)
		if errors.Is(err, fs.ErrNotExist) {
			continue
		}
		if err != nil {
			return nil, err
		}
		var records []designRecord
		if err := json.Unmarshal(body, &records); err != nil {
			return nil, err
		}
		work.remember(name, body)
		work.indexes[page] = records
		for _, record := range records {
			if !validSharedDesign(record) {
				return nil, fmt.Errorf("設計稿索引格式有誤：%s", page)
			}
			item := sharedItem{Kind: "design", Page: page, ID: record.ID, Design: &record}
			file, err := collabLocalBytes(root, item.imagePath())
			if err != nil {
				return nil, fmt.Errorf("無法讀取設計稿圖片 %s：%w", page, err)
			}
			item.Image = collabFile{Hash: collabHash(file), Size: len(file)}
			work.remember(item.imagePath(), file)
			work.items[item.key()] = item
		}
	}
	return work, nil
}

func (w *itemWorkspace) remember(name string, data []byte) {
	if data != nil {
		w.before[name] = collabFile{Hash: collabHash(data), Size: len(data)}
	}
}

func validSharedDesign(d designRecord) bool {
	return designID.MatchString(d.ID) && (d.ImageID == "" || designID.MatchString(d.ImageID)) &&
		(d.Format == "" || d.Format == "svg" || d.Format == "png") &&
		(d.Target == "" || d.Target == "desktop" || d.Target == "mobile" ||
			strings.HasPrefix(d.Target, "state:") && len(d.Target) <= 512)
}

func (s *collabSession) itemDevice() (string, error) {
	if s.device != "" {
		return s.device, nil
	}
	device, err := collabDevice()
	s.device = device
	return device, err
}

func (s *collabSession) sharedItems(ctx context.Context, head string) (map[string]sharedItem, error) {
	items := map[string]sharedItem{}
	err := s.readJSON(ctx, head, sharedItemsPath, &items)
	if errors.Is(err, errCollabMissing) {
		return items, nil
	}
	if err != nil {
		return nil, err
	}
	if items == nil {
		return nil, errors.New("線上補充與設計稿清單格式無效")
	}
	for key, item := range items {
		if key != item.key() || !collabIDPattern.MatchString(item.ID) ||
			!collabIDPattern.MatchString(item.Device) || !collabIDPattern.MatchString(item.Revision) || !validItemPage(item.Page) {
			return nil, errors.New("線上補充或設計稿資料格式無效")
		}
		switch item.Kind {
		case "note":
			if !item.Deleted && (strings.TrimSpace(item.Text) == "" || len(item.Text) > 5<<20) {
				return nil, errors.New("線上補充內容格式無效")
			}
		case "design":
			if !designPage.MatchString(item.Page) || (!item.Deleted &&
				(item.Design == nil || item.Design.ID != item.ID || !validSharedDesign(*item.Design) || !validCollabFile(item.Image))) {
				return nil, errors.New("線上設計稿內容格式無效")
			}
		default:
			return nil, errors.New("線上協作項目類型無效")
		}
	}
	return items, nil
}

func designDeleteMarker(key string) string {
	return collabLocal + "/deleted-designs/" + collabHash([]byte(key))
}

func (s *collabSession) uploadItems(ctx context.Context) (int, error) {
	if s.state.Version == "" {
		return 0, errors.New("請先發布或下載第一個正式版")
	}
	device, err := s.itemDevice()
	if err != nil {
		return 0, err
	}
	work, err := openItemWorkspace(s.root, device)
	if err != nil {
		return 0, err
	}
	changes := map[string]sharedItem{}
	for key, item := range work.items {
		track := s.state.Items[key]
		if track.Revision == "" && item.Design != nil &&
			s.state.Base[item.imagePath()].Hash == item.Image.Hash &&
			s.state.Base[item.designPath()].Hash == work.before[item.designPath()].Hash {
			continue
		}
		if item.fingerprint() != track.Hash {
			changes[key] = item
		}
	}
	for key, track := range s.state.Items {
		if track.Hash == "" || work.items[key].ID != "" {
			continue
		}
		kind, target, found := strings.Cut(key, ":")
		end := strings.LastIndex(target, ":")
		if !found || end < 0 {
			continue
		}
		_, marker := s.root.Lstat(designDeleteMarker(key))
		if kind == "note" && work.draft.Deleted[key] || kind == "design" && marker == nil {
			changes[key] = sharedItem{Kind: kind, Page: target[:end], ID: target[end+1:], Deleted: true}
		}
	}
	if len(changes) == 0 {
		return 0, nil
	}
	reportCollabTransfer(ctx, "上傳補充與設計稿", 0, len(changes))
	operation := collabID()
	for attempt := 0; attempt < 3; attempt++ {
		head, err := s.remote.head(ctx)
		if err != nil {
			return 0, err
		}
		items, err := s.sharedItems(ctx, head)
		if err != nil {
			return 0, err
		}
		writes := map[string]func() ([]byte, error){}
		done := 0
		for key, item := range changes {
			track := s.state.Items[key]
			current := items[key]
			if current.Revision == operation || current.ID != "" && current.fingerprint() == item.fingerprint() {
				continue
			}
			if current.ID != "" && track.Revision != current.Revision {
				return 0, fmt.Errorf("%s 有更新的線上補充或設計稿，請先下載並確認差異", item.Page)
			}
			item.Author, item.Device = track.Author, track.Device
			if item.Device == "" {
				item.Author, item.Device = s.state.Author, device
			}
			item.Revision = operation
			if item.Design != nil {
				if current.Image.Hash == item.Image.Hash {
					item.Image = current.Image
				} else {
					item.Image.Object = collabID()
					s.put(writes, s.invite.objectPath(item.Image.Object), s.localObject(item.imagePath(), item.Image))
				}
			}
			items[key] = item
			done++
		}
		if done != 0 {
			s.putJSON(writes, sharedItemsPath, items)
			if err := s.remote.commit(ctx, head, writes); err != nil {
				if errors.Is(err, errCollabRace) {
					continue
				}
				latest, readErr := s.remote.head(ctx)
				if readErr != nil {
					return 0, err
				}
				confirmed, readErr := s.sharedItems(ctx, latest)
				if readErr != nil {
					return 0, err
				}
				for key := range changes {
					if confirmed[key].Revision != items[key].Revision {
						return 0, err
					}
				}
			}
		}
		if s.state.Items == nil {
			s.state.Items = map[string]itemTrack{}
		}
		for key := range changes {
			item := items[key]
			s.state.Items[key] = itemTrack{item.Revision, item.fingerprint(), item.Author, item.Device}
		}
		s.recordActivity(collabActivity{ID: operation, Kind: "upload-items", At: time.Now().UTC(),
			Author: s.state.Author, Version: s.state.Version, Count: len(changes)})
		return len(changes), s.save()
	}
	return 0, errCollabRace
}

// Older clients uploaded only proposal snapshots. Recover additions from those
// snapshots without inferring deletions from an incomplete list.
func (s *collabSession) legacyItems(ctx context.Context, head string, version collabVersion, items map[string]sharedItem) error {
	proposals, err := s.downloadProposalsAt(ctx, head)
	if err != nil {
		return err
	}
	for _, proposal := range proposals {
		if status := version.Handled[proposal.ID].Status; status != "" && status != "待確認" {
			continue
		}
		dir := collabLocal + "/proposals/" + proposal.ID + "/"
		for _, change := range proposal.Changes {
			if change.After.Object == "" {
				continue
			}
			if change.Path == collabDraft {
				raw, err := collabLocalBytes(s.root, dir+"after/"+change.Path)
				if err != nil {
					return err
				}
				var draft pendingDraft
				if err := parseAssignment(raw, "window.FILL_PENDING=", &draft); err != nil {
					return err
				}
				for key, note := range draftItems(draft, proposal.Device) {
					if _, exists := items[key]; !exists {
						note.Author, note.Device, note.Revision = proposal.Author, proposal.Device, proposal.ID
						items[key] = note
					}
				}
				continue
			}
			page, name, found := strings.Cut(strings.TrimPrefix(change.Path, designAssets), "/")
			if !strings.HasPrefix(change.Path, designAssets) || !found || name != "index.json" || !designPage.MatchString(page) {
				continue
			}
			var index []designRecord
			if err := readCollabJSON(s.root, dir+"after/"+change.Path, &index); err != nil {
				return err
			}
			for _, record := range index {
				item := sharedItem{Kind: "design", Page: page, ID: record.ID, Design: &record,
					Author: proposal.Author, Device: proposal.Device, Revision: proposal.ID}
				if _, exists := items[item.key()]; exists || !validSharedDesign(record) {
					continue
				}
				for _, image := range proposal.Changes {
					if image.Path == item.imagePath() && image.After.Object != "" {
						item.Image = image.After
						item.cachedImage = dir + "after/" + image.Path
						items[item.key()] = item
						break
					}
				}
			}
		}
	}
	return nil
}

func (s *collabSession) downloadItems(ctx context.Context, choices []itemDecision) (itemDownload, error) {
	result := itemDownload{Conflicts: []itemConflict{}}
	device, err := s.itemDevice()
	if err != nil {
		return result, err
	}
	head, err := s.remote.head(ctx)
	if err != nil {
		return result, err
	}
	version, err := s.current(ctx, head)
	if err != nil {
		return result, err
	}
	items, err := s.sharedItems(ctx, head)
	if err != nil {
		return result, err
	}
	reportCollabTransfer(ctx, "下載補充與設計稿", 0, len(items))
	if err := s.legacyItems(ctx, head, version, items); err != nil {
		return result, err
	}
	work, err := openItemWorkspace(s.root, device)
	if err != nil {
		return result, err
	}
	decisions := map[string]itemDecision{}
	for _, choice := range choices {
		if _, duplicate := decisions[choice.Key]; duplicate {
			return result, errors.New("同一項目只能選一個處理方式")
		}
		decisions[choice.Key] = choice
	}
	if s.state.Items == nil {
		s.state.Items = map[string]itemTrack{}
	}
	keys := make([]string, 0, len(items))
	for key := range items {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	var pendingNotes []sharedItem
	for _, key := range keys {
		item, here := items[key], work.items[key]
		track := s.state.Items[key]
		if track.Revision == item.Revision {
			continue
		}
		localHash := ""
		if here.ID != "" {
			localHash = here.fingerprint()
		}
		remoteHash := item.fingerprint()
		explicitLocalDelete := work.draft.Deleted[key]
		if item.Kind == "design" {
			_, marker := s.root.Lstat(designDeleteMarker(key))
			explicitLocalDelete = marker == nil && here.ID == "" && track.Hash != ""
		}
		if localHash != remoteHash && (here.ID != "" && (item.Deleted || localHash != track.Hash) || explicitLocalDelete) {
			choice, decided := decisions[key]
			if !decided {
				result.Conflicts = append(result.Conflicts, itemConflict{
					itemDecision: itemDecision{Key: key, Revision: item.Revision, Local: localHash},
					Page:         item.Page, Kind: item.Kind, Author: item.Author, Here: itemLabel(here),
					There: itemLabel(item), Remove: item.Deleted, LocalImage: here.Design != nil,
					RemoteImage: item.Design != nil && !item.Deleted,
				})
				continue
			}
			if choice.Revision != item.Revision || choice.Local != localHash {
				return result, errors.New("本機或線上資料已變更，請重新下載後再確認")
			}
			delete(decisions, key)
			if !choice.Apply {
				s.state.Items[key] = itemTrack{item.Revision, localHash, item.Author, item.Device}
				continue
			}
		}
		s.state.Items[key] = itemTrack{item.Revision, remoteHash, item.Author, item.Device}
		if localHash != remoteHash {
			result.Applied++
		}
		if item.Kind == "note" && (!item.Deleted || here.ID != "") {
			pendingNotes = append(pendingNotes, item)
		}
		if item.Kind == "design" && localHash != remoteHash {
			if err := work.applyDesign(ctx, s, head, item); err != nil {
				return result, err
			}
		}
	}
	if len(decisions) != 0 {
		return result, errors.New("待確認清單已變更，請重新下載")
	}
	// Record all old IDs before adding or removing entries, so duplicate legacy
	// texts keep their distinct identities during a merge.
	if len(pendingNotes) != 0 {
		if err := work.applyNotes(pendingNotes, device); err != nil {
			return result, err
		}
	}
	if work.draftDirty {
		work.draft.SyncRevision = collabID()
		work.draft.Updated = time.Now().Format("2006-01-02 15:04")
		work.files[collabDraft] = func() ([]byte, error) { return encodeItemDraft(work.draft) }
	}
	if result.Applied != 0 || len(choices) != 0 {
		s.recordActivity(collabActivity{ID: collabID(), Kind: "download-items", At: time.Now().UTC(),
			Author: s.state.Author, Version: s.state.Version, Count: result.Applied, Pending: len(result.Conflicts)})
	}
	if err := installCollabFiles(s.root, work.files, work.before, s.state); err != nil {
		return result, err
	}
	reportCollabTransfer(ctx, "下載補充與設計稿", len(items), len(items))
	return result, nil
}

func itemLabel(item sharedItem) string {
	if item.Design != nil {
		return strings.TrimSpace(item.Design.Title + "\n" + item.Design.Description)
	}
	return item.Text
}

func (s *collabSession) previewItemImage(ctx context.Context, key, stamp, side string) (any, error) {
	var item sharedItem
	var data []byte
	switch side {
	case "local":
		device, err := s.itemDevice()
		if err != nil {
			return nil, err
		}
		work, err := openItemWorkspace(s.root, device)
		if err != nil {
			return nil, err
		}
		item = work.items[key]
		if item.Design == nil || item.fingerprint() != stamp {
			return nil, errors.New("本機設計稿已變更，請重新下載並比對")
		}
		data, err = collabLocalBytes(s.root, item.imagePath())
		if err != nil {
			return nil, err
		}
	case "remote":
		head, err := s.remote.head(ctx)
		if err != nil {
			return nil, err
		}
		items, err := s.sharedItems(ctx, head)
		if err != nil {
			return nil, err
		}
		if _, exists := items[key]; !exists {
			version, err := s.current(ctx, head)
			if err != nil {
				return nil, err
			}
			if err := s.legacyItems(ctx, head, version, items); err != nil {
				return nil, err
			}
		}
		item = items[key]
		if item.Design == nil || item.Deleted || item.Revision != stamp {
			return nil, errors.New("線上設計稿已變更，請重新下載並比對")
		}
		data, err = s.sharedImage(ctx, head, item)
		if err != nil {
			return nil, err
		}
	default:
		return nil, errors.New("無法辨識要預覽的設計稿版本")
	}
	mime := "image/svg+xml"
	if item.Design.Format == "png" {
		mime = "image/png"
	}
	return map[string]any{"mime": mime, "data": data}, nil
}

func (w *itemWorkspace) applyNotes(items []sharedItem, device string) error {
	type noteSource struct {
		Designer []string `json:"designer"`
		Title    string   `json:"title"`
	}
	var originals map[string]noteSource
	var extras struct {
		Designer map[string]noteSource `json:"_designer"`
	}
	for _, item := range items {
		row := w.draft.Notes[item.Page]
		if row == nil {
			if originals == nil {
				raw, err := collabLocalBytes(w.root, "assets/dev_notes.js")
				if err != nil && !errors.Is(err, fs.ErrNotExist) {
					return err
				}
				originals = map[string]noteSource{}
				if raw != nil {
					if err := parseAssignment(raw, "window.DEV_NOTES=", &extras); err != nil {
						return err
					}
					var values map[string]json.RawMessage
					if err := parseAssignment(raw, "window.DEV_NOTES=", &values); err != nil {
						return err
					}
					for key, raw := range values {
						var source noteSource
						if json.Unmarshal(raw, &source) == nil {
							originals[key] = source
						}
					}
				}
			}
			source, exists := originals[item.Page]
			if !exists || source.Designer == nil {
				source = extras.Designer[item.Page]
			}
			row = &pendingPage{Before: append([]string{}, source.Designer...), Notes: append([]string{}, source.Designer...), Title: source.Title}
			w.draft.Notes[item.Page] = row
		}
		alignPendingRow(row, item.Page, device)
		index := slices.IndexFunc(row.Collab, func(origin itemOrigin) bool { return origin.ID == item.ID })
		switch {
		case item.Deleted && index >= 0:
			row.Notes = slices.Delete(row.Notes, index, index+1)
			row.From = slices.Delete(row.From, index, index+1)
			row.FromIndex = slices.Delete(row.FromIndex, index, index+1)
			row.Collab = slices.Delete(row.Collab, index, index+1)
		case !item.Deleted:
			origin := itemOrigin{item.ID, item.Author, item.Device != device}
			if index < 0 {
				row.Notes = append(row.Notes, item.Text)
				row.From = append(row.From, nil)
				row.FromIndex = append(row.FromIndex, nil)
				row.Collab = append(row.Collab, origin)
			} else {
				row.Notes[index], row.Collab[index] = item.Text, origin
			}
		}
		delete(w.draft.Deleted, item.key())
		if row.Before == nil {
			row.Before = []string{}
		}
		row.At = time.Now().Format("2006-01-02 15:04")
		row.Revision = collabID()
		if slices.Equal(row.Notes, row.Before) {
			delete(w.draft.Notes, item.Page)
		}
		w.draftDirty = true
	}
	return nil
}

func alignPendingRow(row *pendingPage, page, device string) {
	count := len(row.Notes)
	if len(row.Collab) != count {
		row.Collab = make([]itemOrigin, count)
	}
	if len(row.From) != count {
		row.From = make([]*string, count)
	}
	available := map[int]bool{}
	for i := range row.Before {
		available[i] = true
	}
	indexed := len(row.FromIndex) == count
	if !indexed {
		row.FromIndex = make([]*int, count)
	}
	ordinals := map[string]int{}
	for i, note := range row.Notes {
		ordinal := ordinals[note]
		ordinals[note]++
		if indexed && row.FromIndex[i] != nil {
			delete(available, *row.FromIndex[i])
		} else if !indexed && row.Collab[i].ID == "" {
			ref := note
			if row.From[i] != nil {
				ref = *row.From[i]
			}
			for pos, text := range row.Before {
				if ref == text && available[pos] {
					row.FromIndex[i], row.From[i] = &pos, &row.Before[pos]
					delete(available, pos)
					break
				}
			}
		}
		if row.Collab[i].ID == "" && (row.FromIndex[i] == nil || *row.FromIndex[i] < 0 ||
			*row.FromIndex[i] >= len(row.Before) || row.Before[*row.FromIndex[i]] != note) {
			row.Collab[i].ID = legacyNoteID(device, page, note, ordinal)
		}
	}
}

func (w *itemWorkspace) applyDesign(ctx context.Context, s *collabSession, head string, item sharedItem) error {
	records := w.indexes[item.Page]
	index := slices.IndexFunc(records, func(record designRecord) bool { return record.ID == item.ID })
	// Retain prior image files so the current formal version and older previews
	// can still refer to them. The design index controls what the page displays.
	switch {
	case item.Deleted && index >= 0:
		records = slices.Delete(records, index, index+1)
	case !item.Deleted:
		name := item.imagePath()
		if _, known := w.before[name]; !known {
			existing, err := collabLocalBytes(w.root, name)
			if err != nil && !errors.Is(err, fs.ErrNotExist) {
				return err
			}
			w.remember(name, existing)
		}
		if w.before[name].Hash != item.Image.Hash {
			w.files[name] = func() ([]byte, error) {
				data, err := s.sharedImage(ctx, head, item)
				if err != nil {
					return nil, err
				}
				if item.Design.Format == "png" {
					if len(data) < 33 || !bytes.HasPrefix(data, []byte("\x89PNG\r\n\x1a\n")) || string(data[12:16]) != "IHDR" {
						return nil, errors.New("線上設計稿的 PNG 格式無效")
					}
				} else if !validDesignSVG(data) {
					return nil, errors.New("線上設計稿的 SVG 格式無效")
				}
				return data, nil
			}
		}
		item.Design.Shared = nil
		if index < 0 {
			records = append(records, *item.Design)
		} else {
			records[index] = *item.Design
		}
	}
	w.indexes[item.Page] = records
	w.files[item.designPath()] = func() ([]byte, error) { return json.Marshal(w.indexes[item.Page]) }
	return nil
}

func (s *collabSession) sharedImage(ctx context.Context, head string, item sharedItem) ([]byte, error) {
	if item.cachedImage == "" {
		return s.file(ctx, head, item.Image)
	}
	data, err := collabLocalBytes(s.root, item.cachedImage)
	if err == nil && (len(data) != item.Image.Size || collabHash(data) != item.Image.Hash) {
		return nil, errors.New("舊版設計稿快取驗證失敗")
	}
	return data, err
}

func isSharedDesignPath(name string) bool {
	return strings.HasPrefix(name, designAssets) && path.Ext(name) != ""
}
