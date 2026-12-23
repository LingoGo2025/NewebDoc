package main

import (
	"context"
	"encoding/json"
	"slices"
	"testing"
)

func itemTestDraft(t *testing.T, s *collabSession) pendingDraft {
	t.Helper()
	draft, _, err := readItemDraft(s.root)
	if err != nil {
		t.Fatal(err)
	}
	return draft
}

func itemTestSaveDraft(t *testing.T, s *collabSession, draft pendingDraft) {
	t.Helper()
	raw, err := encodeItemDraft(draft)
	if err != nil {
		t.Fatal(err)
	}
	localFile(t, s, collabDraft, string(raw))
}

func TestSharedItemsImportLegacyProposalIntoOriginalPage(t *testing.T) {
	ctx := context.Background()
	cloud, invite := newTestCollabCloud(), testInvite()
	mac := openCollabTest(t, cloud, invite, "Mac")
	windows := openCollabTest(t, cloud, invite, "Windows")
	seedCollabProject(t, mac)
	localFile(t, mac, "assets/dev_notes.js", `window.DEV_NOTES={"A06":{"designer":["正式版原有補充"]}};`)
	publishTest(t, mac)
	downloadTest(t, windows)
	legacyProposalTest(t, windows, map[string]string{
		collabDraft: `window.FILL_PENDING={"notes":{"A06":{"before":["正式版原有補充"],"notes":["正式版原有補充","跨裝置測試"],"fromIndex":[0,null]}}};`})
	result, err := mac.downloadItems(ctx, nil)
	if err != nil || result.Applied != 1 || len(result.Conflicts) != 0 {
		t.Fatalf("首次下載：%+v，%v", result, err)
	}
	draft := itemTestDraft(t, mac)
	notes := draft.Notes["A06"]
	if !slices.Equal(notes.Notes, []string{"正式版原有補充", "跨裝置測試"}) ||
		!notes.Collab[1].External || notes.Collab[1].Author != "Windows" || notes.FromIndex[1] != nil ||
		draft.Notes["A02"].Notes[0] != "LOCAL_NOTE" {
		t.Fatalf("未保留正式版、本機補充或來源：%+v", draft)
	}
	result, err = mac.downloadItems(ctx, nil)
	if err != nil || result.Applied != 0 || len(itemTestDraft(t, mac).Notes["A06"].Notes) != 2 {
		t.Fatalf("重複下載：%+v，%v", result, err)
	}
}

func TestSharedItemsDoNotOverwriteOrDeleteWithoutConsent(t *testing.T) {
	ctx := context.Background()
	cloud, invite := newTestCollabCloud(), testInvite()
	windows := openCollabTest(t, cloud, invite, "Windows")
	mac := openCollabTest(t, cloud, invite, "Mac")
	other := openCollabTest(t, cloud, invite, "Other")
	seedCollabProject(t, windows)
	first := publishTest(t, windows)
	downloadTest(t, mac)
	downloadTest(t, other)
	noteID, designID := collabID(), collabID()
	noteKey := (sharedItem{ID: noteID, Kind: "note", Page: "A06"}).key()
	designKey := (sharedItem{ID: designID, Kind: "design", Page: "A06"}).key()
	svg := `<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>`
	index := designAssets + "A06/index.json"
	image := designAssets + "A06/" + designID + ".svg"
	design := designRecord{ID: designID, Title: "Windows 設計稿"}
	jsonIndex, _ := json.Marshal([]designRecord{design})
	localFile(t, windows, index, string(jsonIndex))
	localFile(t, windows, image, svg)
	itemTestSaveDraft(t, windows, pendingDraft{Notes: map[string]*pendingPage{
		"A06": {Before: []string{}, Notes: []string{"Windows 補充"}, Collab: []itemOrigin{{ID: noteID}}},
	}})
	if n, err := windows.uploadItems(ctx, false); n != 2 || err != nil {
		t.Fatalf("上傳：%d，%v", n, err)
	}
	if !slices.Equal([]string{windows.state.Version, mac.state.Version}, []string{first.Version, first.Version}) {
		t.Fatal("補充與設計稿不應改變正式版")
	}
	if n, err := windows.uploadItems(ctx, false); n != 0 || err != nil {
		t.Fatalf("重複上傳：%d，%v", n, err)
	}
	if result, err := mac.downloadItems(ctx, nil); result.Applied != 2 || err != nil {
		t.Fatalf("下載：%+v，%v", result, err)
	}
	assertLocal(t, mac, image, svg)
	if result, err := other.downloadItems(ctx, nil); result.Applied != 2 || err != nil {
		t.Fatalf("第三台下載：%+v，%v", result, err)
	}
	draft := itemTestDraft(t, mac)
	draft.Notes["A06"].Notes[0] = "Mac 本機編輯"
	itemTestSaveDraft(t, mac, draft)

	draft = itemTestDraft(t, windows)
	draft.Notes["A06"].Notes[0] = "Windows 新版"
	itemTestSaveDraft(t, windows, draft)
	if n, err := windows.uploadItems(ctx, false); n != 1 || err != nil {
		t.Fatalf("上傳新版：%d，%v", n, err)
	}
	if n, err := mac.uploadItems(ctx, false); n != 0 || err != nil {
		t.Fatalf("較舊的本機變更不應覆蓋線上的並行變更：%d，%v", n, err)
	}
	result, err := mac.downloadItems(ctx, nil)
	if len(result.Conflicts) != 1 || err != nil || result.Conflicts[0].Here != "Mac 本機編輯" {
		t.Fatalf("並行衝突：%+v，%v", result, err)
	}
	if _, err := mac.downloadItems(ctx, []itemDecision{result.Conflicts[0].itemDecision}); err != nil {
		t.Fatal(err)
	}
	// 使用者確認以本機為準後，送出成為大家的內容。
	if n, err := mac.uploadItems(ctx, false); n != 1 || err != nil {
		t.Fatalf("確認保留本機後應送出：%d，%v", n, err)
	}
	if result, err := windows.downloadItems(ctx, nil); result.Applied != 1 || err != nil || itemTestDraft(t, windows).Notes["A06"].Notes[0] != "Mac 本機編輯" {
		t.Fatalf("其他成員應收到確認後的內容：%+v，%v", result, err)
	}
	draft = itemTestDraft(t, mac)
	draft.Notes["A06"].Notes[0] = "Mac 又改了一次"
	itemTestSaveDraft(t, mac, draft)
	draft = itemTestDraft(t, windows)
	delete(draft.Notes, "A06")
	itemTestSaveDraft(t, windows, draft)
	if n, err := windows.uploadItems(ctx, false); n != 0 || err != nil {
		t.Fatalf("只有缺少項目不代表刪除：%d，%v", n, err)
	}
	draft.Deleted = map[string]bool{noteKey: true}
	itemTestSaveDraft(t, windows, draft)
	localFile(t, windows, index, "[]")
	if err := collabWrite(windows.root, designDeleteMarker(designKey), nil, 0o600); err != nil {
		t.Fatal(err)
	}
	if n, err := windows.uploadItems(ctx, false); n != 2 || err != nil {
		t.Fatalf("上傳明確刪除：%d，%v", n, err)
	}
	result, err = mac.downloadItems(ctx, nil)
	if len(result.Conflicts) != 1 || result.Applied != 1 || err != nil || itemTestDraft(t, mac).Notes["A06"].Notes[0] != "Mac 又改了一次" {
		t.Fatalf("套用安全刪除並保留本機編輯：%+v，%v", result, err)
	}
	var decisions []itemDecision
	for _, conflict := range result.Conflicts {
		if !conflict.Remove {
			t.Fatalf("未提供刪除提示：%+v", conflict)
		}
		decision := conflict.itemDecision
		decision.Apply = conflict.Kind == "design"
		decisions = append(decisions, decision)
	}
	if result, err := mac.downloadItems(ctx, decisions); len(result.Conflicts) != 0 || result.Applied != 0 || err != nil {
		t.Fatalf("保留本機補充：%+v，%v", result, err)
	}
	assertLocal(t, mac, index, "[]")
	if itemTestDraft(t, mac).Notes["A06"].Notes[0] != "Mac 又改了一次" {
		t.Fatal("未保留 Mac 補充")
	}
	result, err = other.downloadItems(ctx, nil)
	if len(result.Conflicts) != 0 || result.Applied != 2 || err != nil {
		t.Fatalf("另一台自動同步未修改的刪除：%+v，%v", result, err)
	}
	if _, exists := itemTestDraft(t, other).Notes["A06"]; exists {
		t.Fatal("未套用已確認的刪除")
	}
	assertLocal(t, other, index, "[]")
}
