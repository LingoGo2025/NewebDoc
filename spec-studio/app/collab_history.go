package main

import (
	"context"
	"errors"
	"log"
	"path"
	"reflect"
	"sort"
	"strings"
	"time"
)

const collabActivityPath = "activity"

type activityDetail struct {
	Path   string `json:"path,omitempty"`
	Page   string `json:"page,omitempty"`
	Kind   string `json:"kind"`
	Author string `json:"author,omitempty"`
}

func markdownActivityDetails(file string, before, after []byte, author string) []activityDetail {
	old, current := previewPageDigests(before), previewPageDigests(after)
	var details []activityDetail
	for page, digest := range current {
		if previous := old[page]; previous != digest {
			kind := "更新"
			if previous == "" {
				kind = "新增"
			}
			details = append(details, activityDetail{Path: file, Page: page, Kind: kind, Author: author})
		}
	}
	for page := range old {
		if current[page] == "" {
			details = append(details, activityDetail{Path: file, Page: page, Kind: "刪除", Author: author})
		}
	}
	sort.Slice(details, func(i, j int) bool { return details[i].Page < details[j].Page })
	return details
}

func (s *collabSession) proposalActivityDetails(id string) ([]activityDetail, error) {
	if !collabIDPattern.MatchString(id) {
		return nil, errors.New("提案編號無效")
	}
	base := collabLocal + "/proposals/" + id + "/"
	var proposal collabProposal
	if err := readCollabJSON(s.root, base+"proposal.json", &proposal); err != nil {
		return nil, err
	}
	return proposalDetails(proposal, func(side string, change collabChange) ([]byte, error) {
		return collabLocalBytes(s.root, base+side+"/"+change.Path)
	}), nil
}

func proposalDetails(proposal collabProposal, read func(string, collabChange) ([]byte, error)) []activityDetail {
	details := make([]activityDetail, 0, len(proposal.Changes))
	for _, change := range proposal.Changes {
		if !proposalCollabFile(change.Path, true) || isCollabTool(change.Path) {
			continue
		}
		kind := "更新"
		if change.After.Object == "" {
			kind = "刪除"
		} else if change.Before.Object == "" {
			kind = "新增"
		}
		if strings.EqualFold(path.Ext(change.Path), ".md") || change.Path == collabDraft {
			var before, after []byte
			var err error
			if change.Before.Object != "" {
				before, err = read("before", change)
			}
			if err == nil && change.After.Object != "" {
				after, err = read("after", change)
			}
			if err == nil {
				var pages []activityDetail
				if change.Path == collabDraft {
					pages = noteActivityDetails(before, after, proposal.Author)
				} else {
					pages = markdownActivityDetails(change.Path, before, after, proposal.Author)
				}
				if len(pages) != 0 {
					details = append(details, pages...)
					continue
				}
			}
		}
		details = append(details, activityDetail{Path: change.Path, Kind: kind, Author: proposal.Author})
	}
	return details
}

func noteActivityDetails(before, after []byte, author string) []activityDetail {
	var old, current pendingDraft
	if len(before) != 0 && parseAssignment(before, "window.FILL_PENDING=", &old) != nil ||
		len(after) != 0 && parseAssignment(after, "window.FILL_PENDING=", &current) != nil {
		return nil
	}
	var details []activityDetail
	for page, value := range current.Notes {
		if !reflect.DeepEqual(value, old.Notes[page]) {
			kind := "更新"
			if old.Notes[page] == nil {
				kind = "新增"
			}
			details = append(details, activityDetail{Path: "設計者補充", Page: page, Kind: kind, Author: author})
		}
	}
	for page := range old.Notes {
		if current.Notes[page] == nil {
			details = append(details, activityDetail{Path: "設計者補充", Page: page, Kind: "刪除", Author: author})
		}
	}
	sort.Slice(details, func(i, j int) bool { return details[i].Page < details[j].Page })
	return details
}

type collabActivity struct {
	ID      string           `json:"id"`
	Kind    string           `json:"kind"`
	At      time.Time        `json:"at"`
	Author  string           `json:"author,omitempty"`
	Version string           `json:"version,omitempty"`
	Count   int              `json:"count"`
	Pending int              `json:"pending,omitempty"`
	Note    string           `json:"note,omitempty"`
	Error   string           `json:"error,omitempty"`
	Details []activityDetail `json:"details,omitempty"`
	Report  bool             `json:"report,omitempty"`
}

func (s *collabSession) remoteActivity(ctx context.Context, head string) ([]collabActivity, error) {
	var entries []collabActivity
	err := s.readJSON(ctx, head, collabActivityPath, &entries)
	if errors.Is(err, errCollabMissing) {
		return nil, nil
	}
	return entries, err
}

func (s *collabSession) shareActivity(ctx context.Context) ([]collabActivity, error) {
	for attempt := 0; attempt < 3; attempt++ {
		head, err := s.remote.head(ctx)
		if err != nil {
			return nil, err
		}
		entries, err := s.remoteActivity(ctx, head)
		if err != nil {
			return nil, err
		}
		known := make(map[string]bool, len(entries))
		for _, entry := range entries {
			known[entry.Kind+":"+entry.ID] = true
		}
		before := len(entries)
		for _, entry := range s.state.Activity {
			key := entry.Kind + ":" + entry.ID
			if entry.Report && !known[key] {
				entries = append(entries, entry)
				known[key] = true
			}
		}
		if len(entries) == before {
			return entries, nil
		}
		writes := map[string]func() ([]byte, error){}
		s.putJSON(writes, collabActivityPath, entries)
		if err := s.remote.commit(ctx, head, writes); errors.Is(err, errCollabRace) {
			continue
		} else if err != nil {
			return nil, err
		}
		return entries, nil
	}
	return nil, errCollabRace
}

func (s *collabSession) recordActivity(entry collabActivity) {
	for index, previous := range s.state.Activity {
		if previous.ID == entry.ID && previous.Kind == entry.Kind {
			if entry.Report && !previous.Report {
				s.state.Activity[index] = entry
			}
			return
		}
	}
	s.state.Activity = append(s.state.Activity, entry)
}

func (s *collabSession) recordPublishedVersion(version collabVersion) {
	s.recordActivity(collabActivity{ID: version.ID, Kind: "publish", At: version.At, Author: version.Author,
		Version: version.ID, Note: version.Note, Count: -1})
}

func (s *collabSession) syncLog() (any, error) {
	proposals, err := s.downloadedProposals()
	return map[string]any{"activity": s.state.Activity, "proposals": proposals}, err
}

func (s *collabSession) fetchSyncHistory(ctx context.Context) error {
	reportCollabTransfer(ctx, "更新同步紀錄", 0, 0)
	head, err := s.remote.head(ctx)
	if err != nil {
		return err
	}
	version, err := s.current(ctx, head)
	if err != nil {
		return err
	}
	if _, err := s.downloadProposalsAt(ctx, head); err != nil {
		return err
	}
	s.state.Handled = version.Handled
	s.recordPublishedVersion(version)
	return s.cacheSharedActivity(ctx)
}

func (s *collabSession) cacheSharedActivity(ctx context.Context) error {
	activity, err := s.shareActivity(ctx)
	if err != nil {
		return err
	}
	for _, entry := range activity {
		s.recordActivity(entry)
	}
	return s.save()
}

// logFailure 只在本機留下未完成的紀錄，並沿用已存檔的狀態。
func (s *collabSession) logFailure(kind string, operationErr error) {
	persisted, err := readCollabState(s.root)
	if err != nil || persisted.Project == "" {
		return
	}
	snapshot := collabSession{root: s.root, state: persisted}
	snapshot.recordActivity(collabActivity{ID: collabID(), Kind: kind, At: time.Now().UTC(),
		Author: persisted.Author, Version: persisted.Version, Count: -1, Error: operationErr.Error()})
	if err := snapshot.save(); err != nil {
		log.Printf("無法記錄協作傳輸錯誤：%v", err)
	}
}
