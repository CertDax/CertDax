package main

import (
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/miekg/dns"
)

func TestParseRecursionAllow(t *testing.T) {
	def, err := parseRecursionAllow("")
	if err != nil || len(def) == 0 {
		t.Fatalf("defaults: %v %v", def, err)
	}
	none, err := parseRecursionAllow("none")
	if err != nil || len(none) != 0 {
		t.Fatalf("none: %v %v", none, err)
	}
	got, err := parseRecursionAllow("10.8.3.0/24, 203.0.113.7 2001:db8::1")
	if err != nil || len(got) != 3 {
		t.Fatalf("list: %v %v", got, err)
	}
	if got[1].String() != "203.0.113.7/32" || got[2].String() != "2001:db8::1/128" {
		t.Fatalf("bare IPs: %v %v", got[1], got[2])
	}
	if _, err := parseRecursionAllow("10.0.0.0/8,not-an-ip"); err == nil {
		t.Fatal("invalid entry accepted")
	}
}

func TestRecursionAllowed(t *testing.T) {
	allow, _ := parseRecursionAllow("")
	c := &config{RecursionAllow: allow}
	cases := []struct {
		addr net.Addr
		want bool
	}{
		{&net.UDPAddr{IP: net.ParseIP("192.168.1.20"), Port: 5000}, true},
		{&net.UDPAddr{IP: net.ParseIP("172.18.0.5"), Port: 5000}, true}, // Compose network
		{&net.TCPAddr{IP: net.ParseIP("127.0.0.1"), Port: 5000}, true},
		{&net.UDPAddr{IP: net.ParseIP("::ffff:10.1.2.3"), Port: 5000}, true},
		{&net.UDPAddr{IP: net.ParseIP("fd00::5"), Port: 5000}, true},
		{&net.UDPAddr{IP: net.ParseIP("8.8.8.8"), Port: 5000}, false},
		{&net.TCPAddr{IP: net.ParseIP("2001:db8::1"), Port: 5000}, false},
		{nil, false},
	}
	for _, tc := range cases {
		if got := c.recursionAllowed(tc.addr); got != tc.want {
			t.Errorf("%v: got %v, want %v", tc.addr, got, tc.want)
		}
	}
	if (&config{}).recursionAllowed(&net.UDPAddr{IP: net.ParseIP("127.0.0.1")}) {
		t.Error("empty allow list must refuse everyone")
	}
}

// fakeWriter captures the reply and pretends the query came from w.from.
type fakeWriter struct {
	from net.Addr
	msg  *dns.Msg
}

func (w *fakeWriter) LocalAddr() net.Addr         { return &net.UDPAddr{IP: net.IPv4zero, Port: 53} }
func (w *fakeWriter) RemoteAddr() net.Addr        { return w.from }
func (w *fakeWriter) WriteMsg(m *dns.Msg) error   { w.msg = m; return nil }
func (w *fakeWriter) Write(b []byte) (int, error) { return len(b), nil }
func (w *fakeWriter) Close() error                { return nil }
func (w *fakeWriter) TsigStatus() error           { return nil }
func (w *fakeWriter) TsigTimersOnly(bool)         {}
func (w *fakeWriter) Hijack()                     {}

// newForwardingHandler wires a handler to a fake backend that knows no
// records but lists one forwarder, and to a fake upstream that answers
// every A query with 192.0.2.1.
func newForwardingHandler(t *testing.T) *dnsHandler {
	t.Helper()
	pc, err := net.ListenPacket("udp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	upstream := &dns.Server{PacketConn: pc, Handler: dns.HandlerFunc(func(w dns.ResponseWriter, r *dns.Msg) {
		m := new(dns.Msg)
		m.SetReply(r)
		m.Answer = append(m.Answer, &dns.A{
			Hdr: dns.RR_Header{Name: r.Question[0].Name, Rrtype: dns.TypeA, Class: dns.ClassINET, Ttl: 60},
			A:   net.ParseIP("192.0.2.1"),
		})
		w.WriteMsg(m)
	})}
	go upstream.ActivateAndServe()
	t.Cleanup(func() { upstream.Shutdown() })

	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		json.NewEncoder(w).Encode(resolveResponse{
			Name:       r.URL.Query().Get("name"),
			Type:       r.URL.Query().Get("type"),
			Forwarders: []string{pc.LocalAddr().String()},
		})
	}))
	t.Cleanup(backend.Close)

	allow, _ := parseRecursionAllow("")
	cfg := &config{BackendURL: backend.URL, ServerToken: "test", RecursionAllow: allow}
	return newDNSHandler(cfg, &backendClient{cfg: cfg, http: &http.Client{Timeout: 2 * time.Second}})
}

func query(h *dnsHandler, from string, name string, qtype uint16) *dns.Msg {
	r := new(dns.Msg)
	r.SetQuestion(dns.Fqdn(name), qtype)
	w := &fakeWriter{from: &net.UDPAddr{IP: net.ParseIP(from), Port: 40000}}
	h.ServeDNS(w, r)
	return w.msg
}

func TestForwardingOnlyForTrustedClients(t *testing.T) {
	h := newForwardingHandler(t)

	lan := query(h, "192.168.1.20", "example.org", dns.TypeA)
	if lan == nil || lan.Rcode != dns.RcodeSuccess || len(lan.Answer) != 1 || !lan.RecursionAvailable {
		t.Fatalf("LAN client should get the forwarded answer, got %v", lan)
	}

	for _, qtype := range []uint16{dns.TypeA, dns.TypeMX, dns.TypeTXT} {
		out := query(h, "203.0.113.9", "example.org", qtype)
		if out == nil || out.Rcode != dns.RcodeRefused || len(out.Answer) != 0 || out.RecursionAvailable {
			t.Fatalf("internet client, %s: want REFUSED, got %v", dns.TypeToString[qtype], out)
		}
	}
}

func TestAnyIsNotImplemented(t *testing.T) {
	h := newForwardingHandler(t)
	for _, from := range []string{"192.168.1.20", "203.0.113.9"} {
		m := query(h, from, "example.org", dns.TypeANY)
		if m == nil || m.Rcode != dns.RcodeNotImplemented || len(m.Answer) != 0 {
			t.Fatalf("ANY from %s: got %v", from, m)
		}
	}
}

func TestAuthZoneStillAnswersEveryone(t *testing.T) {
	h := newForwardingHandler(t)
	h.cfg.AcmednsAuthZone = "auth.example.com"
	h.cfg.ResolverIPs = []net.IP{net.ParseIP("198.51.100.4")}
	m := query(h, "203.0.113.9", "ns.auth.example.com", dns.TypeA)
	if m == nil || m.Rcode != dns.RcodeSuccess || len(m.Answer) == 0 {
		t.Fatalf("auth-zone glue for an internet client: got %v", m)
	}
}

func TestPruneCacheBoundsSize(t *testing.T) {
	m := map[string]time.Time{}
	past, future := time.Now().Add(-time.Minute), time.Now().Add(time.Minute)
	for i := 0; i < maxCacheEntries; i++ {
		exp := future
		if i%2 == 0 {
			exp = past
		}
		m[fmt.Sprint(i)] = exp
	}
	pruneCache(m, func(v time.Time) time.Time { return v })
	if len(m) != maxCacheEntries/2 {
		t.Fatalf("expired entries kept: %d", len(m))
	}
	for i := 0; len(m) < maxCacheEntries; i++ {
		m[fmt.Sprint("f", i)] = future
	}
	pruneCache(m, func(v time.Time) time.Time { return v })
	if len(m) != 0 {
		t.Fatalf("full cache of fresh entries not cleared: %d", len(m))
	}
}
