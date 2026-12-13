package security

import (
	"encoding/json"
	"os"
	"sort"
)

// Load читает JSON {id: secret} и возвращает отсортированные id.
func Load(path string) []string {
	vaultReal = map[string]string{}
	vaultRev = map[string]string{}
	if path == "" {
		return []string{}
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return []string{}
	}
	var values map[string]any
	if json.Unmarshal(data, &values) != nil {
		return []string{}
	}
	for id, value := range values {
		if s, ok := value.(string); ok && s != "" {
			vaultReal[id] = s
			vaultRev[s] = id
		}
	}
	ids := make([]string, 0, len(vaultReal))
	for id := range vaultReal {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	return ids
}
