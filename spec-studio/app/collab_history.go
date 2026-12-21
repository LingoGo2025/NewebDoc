package main

import (
	"context"
	"log"
	"time"
)

type collabActivity struct {
	ID      string    `json:"id"`
	Kind    string    `json:"kind"`
	At      time.Time `json:"at"`
	Author  string    `json:"author,omitempty"`
	Version string    `json:"version,omitempty"`
	Count   int       `json:"count"`
	Pending int       `json:"pending,omitempty"`
	Note    string    `json:"note,omitempty"`
	Error   string    `json:"error,omitempty"`
}

func (s *collabSession) recordActivity(entry collabActivity) {
	for _, previous := range s.state.Activity {
		if previous.ID == entry.ID && previous.Kind == entry.Kind {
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
	if err != nil {
		return nil, err
	}
	var round collabRound
	if collabIDPattern.MatchString(s.state.Prepared) {
		if err := readCollabJSON(s.root, collabRounds+"/"+s.state.Prepared+"/round.json", &round); err != nil {
			return nil, err
		}
	}
	return map[string]any{"activity": s.state.Activity, "proposals": proposals,
		"handled": s.state.Handled, "round": round}, nil
}

func (s *collabSession) refreshSyncLog(ctx context.Context) (any, error) {
	reportCollabTransfer(ctx, "讀取線上正式版", 0, 0)
	head, err := s.remote.head(ctx)
	if err != nil {
		return nil, err
	}
	version, err := s.current(ctx, head)
	if err != nil {
		return nil, err
	}
	if _, err := s.downloadProposalsAt(ctx, head); err != nil {
		return nil, err
	}
	s.state.Handled = version.Handled
	s.recordPublishedVersion(version)
	if err := s.save(); err != nil {
		return nil, err
	}
	return s.syncLog()
}

func (s *collabSession) logTransferFailure(q collabRequest, operationErr error) {
	var kind string
	switch q.Action {
	case "upload-all", "upload-proposal":
		kind = "upload"
	case "download-safe", "join-package":
		kind = "download"
	case "download-items":
		kind = "download-items"
	case "download", "publish":
		if q.Stamp == "" {
			return
		}
		kind = q.Action
	case "export-package":
		kind = "export"
	case "refresh-sync-log", "download-proposals":
		kind = "refresh"
	default:
		return
	}
	// A failed transfer may have updated the in-memory plan. Only append to committed local state.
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
