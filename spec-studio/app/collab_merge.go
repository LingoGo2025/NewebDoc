package main

import (
	"bytes"
	"encoding/json"
	"encoding/xml"
	"errors"
	"fmt"
	"io"
	"path"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
)

// 多人各自修改同一個檔案時的三方合併：以共同版本為基準，兩邊改到不同段落就自動併在一起，
// 同一段兩邊都改過才列出來讓使用者選。檔案全部的衝突都有答案後才寫入。

type mergeChunk struct {
	ID    string `json:"id"`
	Label string `json:"label"`
	Here  string `json:"here"`
	There string `json:"there"`
	Both  bool   `json:"both,omitempty"` // 可以兩段都保留
}

type fileConflict struct {
	Path   string       `json:"path"`
	Kind   string       `json:"kind"` // text：逐段選；file：整個檔案選；deleted-here／deleted-there：一邊刪除、另一邊修改
	Chunks []mergeChunk `json:"chunks"`
}

type mergeChoice struct {
	Path string `json:"path"`
	ID   string `json:"id"`
	Use  string `json:"use"` // local、cloud、both
}

type merger struct {
	name    string
	choices map[string]string
	used    map[string]bool
	chunks  []mergeChunk
}

func (m *merger) pick(label, base, here, there string, both bool) string {
	id := collabDigest([]string{m.name, label, base, here, there})[:32]
	use := m.choices[id]
	if use == "local" || use == "cloud" || use == "both" && both {
		m.used[id] = true
		return use
	}
	if !slices.ContainsFunc(m.chunks, func(chunk mergeChunk) bool { return chunk.ID == id }) {
		m.chunks = append(m.chunks, mergeChunk{id, label, here, there, both})
	}
	return ""
}

// 工具產生的打包檔，合併後會由 sync.py 重新產生，不需要使用者判斷。
func isGeneratedAsset(name string) bool {
	return strings.HasPrefix(name, "assets/") && strings.HasSuffix(name, ".js")
}

var errMergeWhole = errors.New("這個檔案只能整份選擇")

// file 合併一個檔案；base 為 nil 表示兩邊在共同版本之後各自新增了這個檔案。
func (m *merger) file(base, here, there []byte) ([]byte, error) {
	ext := strings.ToLower(path.Ext(m.name))
	if base == nil {
		switch ext {
		case ".md": // 相同的行視為共同內容，其餘兩邊都保留
			lines := strings.Split(string(there), "\n")
			common := []string{}
			for i, at := range matchLines(lines, strings.Split(string(here), "\n")) {
				if at >= 0 {
					common = append(common, lines[i])
				}
			}
			base = []byte(strings.Join(common, "\n"))
		case ".json", ".js":
		default:
			return nil, errMergeWhole
		}
	}
	switch ext {
	case ".js":
		if isGeneratedAsset(m.name) {
			return mergeScript(m, base, here, there)
		}
	case ".json":
		return mergeJSON(m, base, here, there)
	case ".svg":
		trial := &merger{name: m.name, used: map[string]bool{}}
		merged := trial.text(string(base), string(here), string(there))
		if len(trial.chunks) == 0 && wellFormed(merged) {
			return []byte(merged), nil
		}
	case ".md", ".txt", ".puml", ".html", ".css":
		return []byte(m.text(string(base), string(here), string(there))), nil
	}
	return nil, errMergeWhole
}

func wellFormed(text string) bool {
	decoder := xml.NewDecoder(strings.NewReader(text))
	for {
		if _, err := decoder.Token(); err != nil {
			return errors.Is(err, io.EOF)
		}
	}
}

// ---------- 文字：逐段 ----------

var (
	mergeHeading = regexp.MustCompile(`^#{2,4}[ \t]+(.+?)[ \t]*$`)
	mergeSlot    = regexp.MustCompile(`\[(/?)slot:([a-z-]+)\]`)
	mergePageRow = regexp.MustCompile(`(?m)^###[ \t]+([A-Z]+[0-9]+)[ \t]*[｜|]`)
)

func (m *merger) text(baseText, hereText, thereText string) string {
	split := func(text string) []string { return strings.Split(strings.ReplaceAll(text, "\r\n", "\n"), "\n") }
	base, here, there := split(baseText), split(hereText), split(thereText)
	toHere, toThere := matchLines(base, here), matchLines(base, there)
	html := strings.EqualFold(path.Ext(m.name), ".html")
	label, slot := "", ""
	var out []string
	emit := func(lines ...string) {
		for _, line := range lines {
			if html {
				for _, found := range mergeSlot.FindAllStringSubmatch(line, -1) {
					slot = found[2]
					if found[1] != "" {
						slot = ""
					}
				}
			} else if found := mergeHeading.FindStringSubmatch(line); found != nil {
				label = found[1]
			}
			out = append(out, line)
		}
	}
	b, h, t := 0, 0, 0
	for b <= len(base) {
		stable := b
		for stable < len(base) && (toHere[stable] < 0 || toThere[stable] < 0) {
			stable++
		}
		hereEnd, thereEnd := len(here), len(there)
		if stable < len(base) {
			hereEnd, thereEnd = toHere[stable], toThere[stable]
		}
		where := label
		if html {
			where = slot
			if found := mergeSlot.FindStringSubmatch(strings.Join(slices.Concat(here[h:hereEnd], there[t:thereEnd]), "\n")); where == "" && found != nil {
				where = found[2]
			}
		}
		emit(m.block(where, html && where == "", base[b:stable], here[h:hereEnd], there[t:thereEnd])...)
		if stable == len(base) {
			break
		}
		emit(base[stable])
		b, h, t = stable+1, hereEnd+1, thereEnd+1
	}
	return strings.Join(out, "\n")
}

func (m *merger) block(label string, generated bool, base, here, there []string) []string {
	switch {
	case slices.Equal(here, there), slices.Equal(there, base):
		return here
	case slices.Equal(here, base), generated: // index.html 內容區以外由工具產生，以線上為準再重新產生
		return there
	}
	if len(base) > 1 && len(base) == len(here) && len(base) == len(there) {
		// 逐行替換：相鄰的不同列（例如表格）各自取有修改的一邊。
		out := make([]string, 0, len(base))
		for i := range base {
			out = append(out, m.block(label, false, base[i:i+1], here[i:i+1], there[i:i+1])...)
		}
		return out
	}
	if len(base) == 0 && !samePageAdded(here, there) {
		// 兩邊都在同一個位置新增：都保留，共同的開頭與結尾只留一份。
		head := 0
		for head < len(here) && head < len(there) && here[head] == there[head] {
			head++
		}
		tail := 0
		for tail < len(here)-head && tail < len(there)-head && here[len(here)-1-tail] == there[len(there)-1-tail] {
			tail++
		}
		return slices.Concat(there[:len(there)-tail], here[head:])
	}
	join := func(lines []string) string { return strings.Join(lines, "\n") }
	switch m.pick(label, join(base), join(here), join(there), len(here) > 0 && len(there) > 0) {
	case "cloud":
		return there
	case "both":
		return slices.Concat(there, here)
	}
	return here
}

func samePageAdded(here, there []string) bool {
	pages := map[string]bool{}
	for _, found := range mergePageRow.FindAllStringSubmatch(strings.Join(here, "\n"), -1) {
		pages[found[1]] = true
	}
	for _, found := range mergePageRow.FindAllStringSubmatch(strings.Join(there, "\n"), -1) {
		if pages[found[1]] {
			return true
		}
	}
	return false
}

// matchLines 回傳 a 的每一行對應到 b 的哪一行（-1 為沒有對應），對應關係由上而下遞增。
func matchLines(a, b []string) []int {
	out := make([]int, len(a))
	for i := range out {
		out[i] = -1
	}
	var match func(aLow, aHigh, bLow, bHigh int)
	match = func(aLow, aHigh, bLow, bHigh int) {
		for aLow < aHigh && bLow < bHigh && a[aLow] == b[bLow] {
			out[aLow] = bLow
			aLow, bLow = aLow+1, bLow+1
		}
		for aLow < aHigh && bLow < bHigh && a[aHigh-1] == b[bHigh-1] {
			aHigh, bHigh = aHigh-1, bHigh-1
			out[aHigh] = bHigh
		}
		if aLow == aHigh || bLow == bHigh {
			return
		}
		anchors := uniqueAnchors(a[aLow:aHigh], b[bLow:bHigh])
		if len(anchors) == 0 {
			if (aHigh-aLow)*(bHigh-bLow) <= 4_000_000 {
				for _, pair := range longestCommon(a[aLow:aHigh], b[bLow:bHigh]) {
					out[aLow+pair[0]] = bLow + pair[1]
				}
			}
			return
		}
		i, j := aLow, bLow
		for _, pair := range anchors {
			match(i, aLow+pair[0], j, bLow+pair[1])
			out[aLow+pair[0]] = bLow + pair[1]
			i, j = aLow+pair[0]+1, bLow+pair[1]+1
		}
		match(i, aHigh, j, bHigh)
	}
	match(0, len(a), 0, len(b))
	return out
}

// uniqueAnchors 找兩邊都只出現一次的行，取順序一致的最長一組。
func uniqueAnchors(a, b []string) [][2]int {
	type place struct{ a, b, countA, countB int }
	seen := map[string]*place{}
	for i, line := range a {
		if seen[line] == nil {
			seen[line] = &place{}
		}
		seen[line].a = i
		seen[line].countA++
	}
	for j, line := range b {
		if found := seen[line]; found != nil {
			found.b = j
			found.countB++
		}
	}
	var pairs [][2]int
	for i, line := range a {
		if found := seen[line]; found.countA == 1 && found.countB == 1 {
			pairs = append(pairs, [2]int{i, found.b})
		}
	}
	var tails []int
	previous := make([]int, len(pairs))
	for i, pair := range pairs {
		at := sort.Search(len(tails), func(k int) bool { return pairs[tails[k]][1] >= pair[1] })
		previous[i] = -1
		if at > 0 {
			previous[i] = tails[at-1]
		}
		if at == len(tails) {
			tails = append(tails, i)
		} else {
			tails[at] = i
		}
	}
	if len(tails) == 0 {
		return nil
	}
	out := make([][2]int, len(tails))
	for i, k := len(tails)-1, tails[len(tails)-1]; i >= 0; i, k = i-1, previous[k] {
		out[i] = pairs[k]
	}
	return out
}

func longestCommon(a, b []string) [][2]int {
	width := len(b) + 1
	table := make([]int32, (len(a)+1)*width)
	for i := len(a) - 1; i >= 0; i-- {
		for j := len(b) - 1; j >= 0; j-- {
			if a[i] == b[j] {
				table[i*width+j] = table[(i+1)*width+j+1] + 1
			} else {
				table[i*width+j] = max(table[(i+1)*width+j], table[i*width+j+1])
			}
		}
	}
	var out [][2]int
	for i, j := 0, 0; i < len(a) && j < len(b); {
		switch {
		case a[i] == b[j]:
			out = append(out, [2]int{i, j})
			i, j = i+1, j+1
		case table[(i+1)*width+j] >= table[i*width+j+1]:
			i++
		default:
			j++
		}
	}
	return out
}

// ---------- JSON：逐欄位，有 id 的清單逐筆 ----------

type jsonNode struct {
	raw  string // 純值
	keys []string
	obj  map[string]*jsonNode
	arr  []*jsonNode
}

func parseNode(data []byte) (*jsonNode, error) {
	decoder := json.NewDecoder(bytes.NewReader(bytes.TrimPrefix(data, []byte{0xef, 0xbb, 0xbf})))
	decoder.UseNumber()
	node, err := readNode(decoder)
	if err != nil {
		return nil, err
	}
	if _, err := decoder.Token(); !errors.Is(err, io.EOF) {
		return nil, errors.New("JSON 結尾有多餘的內容")
	}
	return node, nil
}

func readNode(decoder *json.Decoder) (*jsonNode, error) {
	token, err := decoder.Token()
	if err != nil {
		return nil, err
	}
	switch token {
	case json.Delim('{'):
		node := &jsonNode{obj: map[string]*jsonNode{}}
		for decoder.More() {
			key, err := decoder.Token()
			if err != nil {
				return nil, err
			}
			name := key.(string)
			value, err := readNode(decoder)
			if err != nil {
				return nil, err
			}
			if node.obj[name] == nil {
				node.keys = append(node.keys, name)
			}
			node.obj[name] = value
		}
		_, err = decoder.Token()
		return node, err
	case json.Delim('['):
		node := &jsonNode{arr: []*jsonNode{}}
		for decoder.More() {
			value, err := readNode(decoder)
			if err != nil {
				return nil, err
			}
			node.arr = append(node.arr, value)
		}
		_, err = decoder.Token()
		return node, err
	}
	return &jsonNode{raw: rawJSON(token)}, nil
}

func rawJSON(value any) string {
	var out bytes.Buffer
	encoder := json.NewEncoder(&out)
	encoder.SetEscapeHTML(false)
	encoder.Encode(value)
	return strings.TrimSuffix(out.String(), "\n")
}

func (n *jsonNode) write(out *bytes.Buffer) {
	switch {
	case n.obj != nil:
		out.WriteByte('{')
		for i, key := range n.keys {
			if i > 0 {
				out.WriteByte(',')
			}
			out.WriteString(rawJSON(key))
			out.WriteByte(':')
			n.obj[key].write(out)
		}
		out.WriteByte('}')
	case n.arr != nil:
		out.WriteByte('[')
		for i, item := range n.arr {
			if i > 0 {
				out.WriteByte(',')
			}
			item.write(out)
		}
		out.WriteByte(']')
	default:
		out.WriteString(n.raw)
	}
}

func (n *jsonNode) compact() string {
	if n == nil {
		return ""
	}
	var out bytes.Buffer
	n.write(&out)
	return out.String()
}

func (n *jsonNode) pretty(indent string) string {
	if n == nil {
		return ""
	}
	var out bytes.Buffer
	json.Indent(&out, []byte(n.compact()), "", indent)
	return out.String()
}

func (n *jsonNode) text() string {
	var value string
	if n != nil && n.obj == nil && n.arr == nil && json.Unmarshal([]byte(n.raw), &value) == nil {
		return value
	}
	return n.pretty("  ")
}

// byID 回傳以 id 為鍵的內容；清單裡只要有一筆沒有唯一的 id 就不適用。
func (n *jsonNode) byID() ([]string, map[string]*jsonNode, bool) {
	if n == nil {
		return nil, map[string]*jsonNode{}, true
	}
	if n.arr == nil {
		return nil, nil, false
	}
	var order []string
	items := map[string]*jsonNode{}
	for _, item := range n.arr {
		id := ""
		if item.obj != nil && item.obj["id"] != nil {
			id = item.obj["id"].text()
		}
		if id == "" || items[id] != nil {
			return nil, nil, false
		}
		order = append(order, id)
		items[id] = item
	}
	return order, items, true
}

func (m *merger) node(label string, base, here, there *jsonNode) *jsonNode {
	b, h, t := base.compact(), here.compact(), there.compact()
	if h == t || t == b {
		return here
	}
	if h == b {
		return there
	}
	if here != nil && there != nil && here.obj != nil && there.obj != nil && (base == nil || base.obj != nil) {
		old := map[string]*jsonNode{}
		if base != nil {
			old = base.obj
		}
		out := &jsonNode{obj: map[string]*jsonNode{}}
		for _, key := range mergeOrder(there.keys, here.keys) {
			if value := m.node(joinLabel(label, key), old[key], here.obj[key], there.obj[key]); value != nil {
				out.keys = append(out.keys, key)
				out.obj[key] = value
			}
		}
		return out
	}
	if here != nil && there != nil {
		_, old, okBase := base.byID()
		hereOrder, mine, okHere := here.byID()
		thereOrder, theirs, okThere := there.byID()
		if okBase && okHere && okThere {
			out := &jsonNode{arr: []*jsonNode{}}
			for _, id := range mergeOrder(thereOrder, hereOrder) {
				if value := m.node(joinLabel(label, id), old[id], mine[id], theirs[id]); value != nil {
					out.arr = append(out.arr, value)
				}
			}
			return out
		}
	}
	switch label[strings.LastIndex(label, "›")+len("›"):] {
	case " updated", " started", " closed", "updated": // 只是時間，取較晚的
		if here != nil && there != nil && h > t {
			return here
		}
		return there
	}
	if isGeneratedAsset(m.name) || m.name == "衝突檢查.json" {
		return there
	}
	if m.pick(label, base.text(), here.text(), there.text(), false) == "cloud" {
		return there
	}
	return here
}

func joinLabel(label, key string) string {
	if label == "" {
		return key
	}
	return label + " › " + key
}

func mergeOrder(first, second []string) []string {
	seen := stringSet(first)
	out := slices.Clone(first)
	for _, key := range second {
		if !seen[key] {
			out = append(out, key)
		}
	}
	return out
}

func mergeJSON(m *merger, base, here, there []byte) ([]byte, error) {
	var nodes [3]*jsonNode
	for i, data := range [][]byte{base, here, there} {
		if data == nil {
			continue
		}
		node, err := parseNode(data)
		if err != nil {
			return nil, errMergeWhole
		}
		nodes[i] = node
	}
	indent := "  "
	if lines := strings.SplitN(string(there), "\n", 3); len(lines) > 1 {
		if size := len(lines[1]) - len(strings.TrimLeft(lines[1], " ")); size > 0 {
			indent = strings.Repeat(" ", size)
		}
	}
	return []byte(m.node("", nodes[0], nodes[1], nodes[2]).pretty(indent) + "\n"), nil
}

var scriptAssignment = regexp.MustCompile(`(?m)^window\.[A-Z_]+=`)

func mergeScript(m *merger, base, here, there []byte) ([]byte, error) {
	var nodes [3]*jsonNode
	var head []byte
	for i, data := range [][]byte{base, here, there} {
		if data == nil {
			continue
		}
		bounds := scriptAssignment.FindIndex(data)
		if bounds == nil {
			return nil, errMergeWhole
		}
		node, err := parseNode(bytes.TrimSuffix(bytes.TrimSpace(data[bounds[1]:]), []byte(";")))
		if err != nil {
			return nil, errMergeWhole
		}
		nodes[i], head = node, data[:bounds[1]]
	}
	body := strings.ReplaceAll(m.node("", nodes[0], nodes[1], nodes[2]).compact(), "</", `<\/`)
	return slices.Concat(head, []byte(body), []byte(";\n")), nil
}

// ---------- 編號：各自電腦編出的同號，改接在線上編號之後 ----------

var (
	recordID    = regexp.MustCompile(`\b(AI|DEL|C|D)-(\d{3,})\b`)
	decisionRow = regexp.MustCompile(`(?m)^\|[ \t]*D-(\d{3,})[ \t]*\|`)
)

type recordRenames map[string]map[int]int

type recordFamily struct {
	prefix, file string
	read         func([]byte) (map[int]string, error) // 編號 → 內容識別（同一件事兩邊各登錄一次時相同）
}

func jsonRecords(field, identity string) func([]byte) (map[int]string, error) {
	return func(data []byte) (map[int]string, error) {
		out := map[int]string{}
		if data == nil {
			return out, nil
		}
		node, err := parseNode(data)
		if err != nil {
			return nil, err
		}
		if field != "" && node.obj != nil {
			node = node.obj[field]
		}
		if node == nil {
			return out, nil
		}
		for _, item := range node.arr {
			if item.obj == nil || item.obj["id"] == nil {
				continue
			}
			id := item.obj["id"].text()
			number, err := strconv.Atoi(id[strings.LastIndex(id, "-")+1:])
			if err != nil || number == 0 {
				continue
			}
			key := ""
			if identity != "" && item.obj[identity] != nil {
				key = item.obj[identity].text()
			}
			out[number] = key
		}
		return out, nil
	}
}

var recordFamilies = []recordFamily{
	{"AI", "AI處理紀錄.json", jsonRecords("rounds", "")},
	{"DEL", "設計者補充刪除紀錄.json", jsonRecords("", "")},
	{"C", "衝突檢查.json", jsonRecords("items", "key")},
	{"D", "畫面與流程文字規格.md", func(data []byte) (map[int]string, error) {
		out := map[int]string{}
		for _, found := range decisionRow.FindAllSubmatch(data, -1) {
			number, _ := strconv.Atoi(string(found[1]))
			out[number] = ""
		}
		return out, nil
	}},
}

func (r recordRenames) collect(family recordFamily, base, here, there []byte) error {
	old, err := family.read(base)
	if err != nil {
		return err
	}
	mine, err := family.read(here)
	if err != nil {
		return err
	}
	theirs, err := family.read(there)
	if err != nil {
		return err
	}
	next, same, collided := 0, map[string]int{}, false
	for _, records := range []map[int]string{old, theirs} {
		for number := range records {
			next = max(next, number)
		}
	}
	for number, key := range theirs {
		if _, known := old[number]; !known {
			if key != "" {
				same[key] = number
			}
			if _, both := mine[number]; both {
				collided = true
			}
		}
	}
	if !collided {
		return nil
	}
	added := []int{}
	for number := range mine {
		if _, known := old[number]; !known {
			added = append(added, number)
		}
	}
	sort.Ints(added)
	r[family.prefix] = map[int]int{}
	for _, number := range added {
		if twin, ok := same[mine[number]]; ok && mine[number] != "" {
			r[family.prefix][number] = twin
			continue
		}
		next++
		r[family.prefix][number] = next
	}
	return nil
}

func (r recordRenames) apply(data []byte) []byte {
	return recordID.ReplaceAllFunc(data, func(found []byte) []byte {
		prefix, digits, _ := strings.Cut(string(found), "-")
		number, _ := strconv.Atoi(digits)
		if target, ok := r[prefix][number]; ok {
			return fmt.Appendf(nil, "%s-%0*d", prefix, len(digits), target)
		}
		return found
	})
}

func hasRecordIDs(name string) bool {
	switch path.Ext(name) {
	case ".md", ".json":
		return true
	}
	return name == collabDraft || isGeneratedAsset(name) && name != "assets/svg_sources.js"
}
