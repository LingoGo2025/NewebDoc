package main

import (
	"context"
	"errors"
	"io/fs"
	"sync/atomic"
	"time"
)

type collabTransfer struct {
	Stage string `json:"stage"`
	Done  int    `json:"done"`
	Total int    `json:"total"`
}

type collabTransferKey struct{}

var currentCollabTransfer atomic.Pointer[collabTransfer]

func trackCollabTransfer(ctx context.Context) context.Context {
	currentCollabTransfer.Store(&collabTransfer{Stage: "準備中"})
	return context.WithValue(ctx, collabTransferKey{}, true)
}

func reportCollabTransfer(ctx context.Context, stage string, done, total int) {
	if ctx.Value(collabTransferKey{}) == true {
		currentCollabTransfer.Store(&collabTransfer{Stage: stage, Done: done, Total: total})
	}
}

type collabDownloadSummary struct {
	Version    string       `json:"version"`
	Count      int          `json:"count"`
	Pending    int          `json:"pending"`
	Items      itemDownload `json:"items"`
	ItemsError string       `json:"itemsError,omitempty"`
}

func (s *collabSession) downloadSafe(ctx context.Context) (collabDownloadSummary, error) {
	reportCollabTransfer(ctx, "下載｜比對線上版本", 0, 0)
	var summary collabDownloadSummary
	plan, err := s.download(ctx, "", nil, nil)
	if err != nil {
		return summary, err
	}
	for _, change := range plan.Changes {
		switch change.Kind {
		case "download":
			summary.Count++
		case "conflict", "remote-delete":
			summary.Pending++
		}
	}
	result, err := s.download(ctx, plan.Stamp, nil, nil)
	summary.Version = result.Version
	return summary, err
}

func (s *collabSession) uploadChanges(ctx context.Context) (int, error) {
	reportCollabTransfer(ctx, "上傳｜比對本機變更", 0, 0)
	count := 0
	if _, err := s.root.Lstat(collabOutbox + "/proposal.json"); err == nil {
		batch, err := s.uploadProposal(ctx, "", "", nil)
		if err != nil {
			return count, err
		}
		count = len(batch.Changes)
	} else if !errors.Is(err, fs.ErrNotExist) {
		return count, err
	}
	plan, err := s.proposalPlan()
	if err != nil {
		return count, err
	}
	if len(plan.Changes) == 0 {
		if count != 0 || s.skipSharedDrafts {
			return count, nil
		}
		s.recordActivity(collabActivity{ID: collabID(), Kind: "upload", At: time.Now().UTC(),
			Author: s.state.Author, Version: s.state.Version})
		return 0, s.save()
	}
	selected := make([]string, 0, len(plan.Changes))
	for _, change := range plan.Changes {
		selected = append(selected, change.Path)
	}
	batch, err := s.uploadProposal(ctx, plan.Stamp, "", selected)
	return count + len(batch.Changes), err
}

func (s *collabSession) syncForExport(ctx context.Context) error {
	if _, err := s.uploadItems(ctx); err != nil {
		return err
	}
	s.skipSharedDrafts = true
	if _, err := s.uploadChanges(ctx); err != nil {
		return err
	}
	if _, err := s.downloadSafe(ctx); err != nil {
		return err
	}
	_, err := s.downloadItems(ctx, nil)
	return err
}
