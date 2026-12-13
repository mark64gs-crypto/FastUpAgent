package core

// Cut обрезает строку по символам (не по байтам) до n рун.
func Cut(s string, n int) string {
	r := []rune(s)
	if len(r) > n {
		return string(r[:n])
	}
	return s
}

// Last возвращает последние n элементов (или весь срез).
func Last(a []string, n int) []string {
	if len(a) > n {
		return a[len(a)-n:]
	}
	return a
}
