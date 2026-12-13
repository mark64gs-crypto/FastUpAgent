// Пакет protocol — общий формат запросов/ответов JSON-моста Python↔Go.
package protocol

import "encoding/json"

// Request — одна строка JSON на stdin.
type Request struct {
	ID   string                     `json:"id"`
	Tool string                     `json:"tool"`
	Args map[string]json.RawMessage `json:"args"`
}

// Response — одна строка JSON на stdout.
type Response struct {
	ID       string   `json:"id"`
	OK       bool     `json:"ok"`
	Approved bool     `json:"approved,omitempty"`
	Summary  string   `json:"summary,omitempty"`
	Output   string   `json:"output,omitempty"`
	Text     string   `json:"text,omitempty"`
	IDs      []string `json:"ids,omitempty"`
	Tokens   int      `json:"tokens,omitempty"`
	Msg      string   `json:"msg,omitempty"`
	Msgs     []Msg    `json:"msgs,omitempty"`
	Error    string   `json:"error,omitempty"`
}

// Msg — сообщение истории для компакта.
type Msg struct {
	Role    string `json:"role"`
	Content string `json:"content"`
}
