package usage

import (
	"reflect"
	"testing"

	corev1 "k8s.io/api/core/v1"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/apis/meta/v1/unstructured"
)

func obj(apiVersion, kind, ns, name string, spec map[string]interface{}) unstructured.Unstructured {
	return unstructured.Unstructured{Object: map[string]interface{}{
		"apiVersion": apiVersion,
		"kind":       kind,
		"metadata":   map[string]interface{}{"namespace": ns, "name": name},
		"spec":       spec,
	}}
}

func labGateway() unstructured.Unstructured {
	return obj("gateway.networking.k8s.io/v1", "Gateway", "traefik", "lab", map[string]interface{}{
		"listeners": []interface{}{
			map[string]interface{}{"name": "web", "protocol": "HTTP", "port": int64(8000)},
			map[string]interface{}{
				"name": "websecure", "hostname": "*.lab.example",
				"tls": map[string]interface{}{"certificateRefs": []interface{}{
					map[string]interface{}{"name": "lab-wildcard-tls"},
				}},
			},
			map[string]interface{}{
				"name": "ext-1", "hostname": "*.squadra.example",
				"tls": map[string]interface{}{"certificateRefs": []interface{}{
					map[string]interface{}{"kind": "Secret", "name": "ext-squadra-tls", "namespace": "certs"},
				}},
			},
			map[string]interface{}{
				"name": "other", "hostname": "x.other.example",
				"tls": map[string]interface{}{"certificateRefs": []interface{}{
					// not a Secret: ignored
					map[string]interface{}{"group": "example.com", "kind": "Vault", "name": "v"},
				}},
			},
		},
	})
}

func route(ns, name string, hosts []string, parents ...map[string]interface{}) unstructured.Unstructured {
	ps := []interface{}{}
	for _, p := range parents {
		ps = append(ps, p)
	}
	spec := map[string]interface{}{"parentRefs": ps}
	if hosts != nil {
		hs := []interface{}{}
		for _, h := range hosts {
			hs = append(hs, h)
		}
		spec["hostnames"] = hs
	}
	return obj("gateway.networking.k8s.io/v1", "HTTPRoute", ns, name, spec)
}

func names(refs []Ref) []string {
	out := []string{}
	for _, r := range refs {
		out = append(out, r.Kind+" "+r.Name)
	}
	return out
}

func TestGatewaysAndRoutes(t *testing.T) {
	ix := Index{}
	ix.AddGateways(
		[]unstructured.Unstructured{labGateway()},
		[]unstructured.Unstructured{
			// attaches to all listeners; only hostnames under each listener count
			route("mail", "bulwark", []string{"webmail.lab.example", "webmail.squadra.example"},
				map[string]interface{}{"name": "lab", "namespace": "traefik"}),
			// sectionName narrows to websecure
			route("portal", "portal", []string{"portal.lab.example"},
				map[string]interface{}{"name": "lab", "namespace": "traefik", "sectionName": "websecure"}),
			// sectionName to a listener whose hostname does not match: nothing
			route("portal", "mismatch", []string{"portal.lab.example"},
				map[string]interface{}{"name": "lab", "namespace": "traefik", "sectionName": "ext-1"}),
			// no hostnames: inherits the listener hostname
			route("ghost", "ghost", nil,
				map[string]interface{}{"name": "lab", "namespace": "traefik", "sectionName": "ext-1"}),
			// gateway in another namespace (default = route namespace): nothing
			route("ghost", "wrong-ns", []string{"a.lab.example"},
				map[string]interface{}{"name": "lab"}),
			// a Service parent is not a Gateway
			route("traefik", "svc", []string{"a.lab.example"},
				map[string]interface{}{"group": "", "kind": "Service", "name": "lab"}),
		},
	)

	wild, _ := ix.For("traefik/lab-wildcard-tls")
	if got, want := names(wild), []string{"Gateway traefik/lab", "HTTPRoute mail/bulwark", "HTTPRoute portal/portal"}; !reflect.DeepEqual(got, want) {
		t.Fatalf("lab wildcard: got %v want %v", got, want)
	}
	if !reflect.DeepEqual(wild[0].Hosts, []string{"*.lab.example"}) {
		t.Fatalf("gateway hosts: %v", wild[0].Hosts)
	}
	if !reflect.DeepEqual(wild[1].Hosts, []string{"webmail.lab.example"}) {
		t.Fatalf("bulwark hosts on websecure: %v", wild[1].Hosts)
	}

	ext, _ := ix.For("certs/ext-squadra-tls")
	if got, want := names(ext), []string{"Gateway traefik/lab", "HTTPRoute ghost/ghost", "HTTPRoute mail/bulwark"}; !reflect.DeepEqual(got, want) {
		t.Fatalf("ext: got %v want %v", got, want)
	}
	if !reflect.DeepEqual(ext[1].Hosts, []string{"*.squadra.example"}) || !reflect.DeepEqual(ext[2].Hosts, []string{"webmail.squadra.example"}) {
		t.Fatalf("ext hosts: %v / %v", ext[1].Hosts, ext[2].Hosts)
	}

	if refs, _ := ix.For("traefik/v"); len(refs) != 0 {
		t.Fatalf("non-secret ref indexed: %v", refs)
	}
}

func TestIntersect(t *testing.T) {
	cases := []struct {
		listener string
		hosts    []string
		want     []string
		ok       bool
	}{
		{"", nil, nil, true},
		{"", []string{"a.b"}, []string{"a.b"}, true},
		{"a.b", nil, []string{"a.b"}, true},
		{"*.b", []string{"a.b", "x.c"}, []string{"a.b"}, true},
		{"*.b", []string{"b"}, nil, false},
		{"a.b", []string{"*.b"}, []string{"*.b"}, true},
		{"A.B", []string{"a.b"}, []string{"a.b"}, true},
		{"a.b", []string{"c.b"}, nil, false},
	}
	for _, c := range cases {
		got, ok := Intersect(c.listener, c.hosts)
		if ok != c.ok || !reflect.DeepEqual(got, c.want) {
			t.Errorf("Intersect(%q, %v) = %v, %v; want %v, %v", c.listener, c.hosts, got, ok, c.want, c.ok)
		}
	}
}

func pod(name string, labels map[string]string, owner *metav1.OwnerReference, phase corev1.PodPhase, vols ...corev1.Volume) corev1.Pod {
	p := corev1.Pod{
		ObjectMeta: metav1.ObjectMeta{Namespace: "mail", Name: name, Labels: labels},
		Spec:       corev1.PodSpec{Volumes: vols},
		Status:     corev1.PodStatus{Phase: phase},
	}
	if owner != nil {
		p.OwnerReferences = []metav1.OwnerReference{*owner}
	}
	return p
}

func ctrlRef(kind, name string) *metav1.OwnerReference {
	yes := true
	return &metav1.OwnerReference{Kind: kind, Name: name, Controller: &yes}
}

func secretVol(name string) corev1.Volume {
	return corev1.Volume{Name: "v-" + name, VolumeSource: corev1.VolumeSource{Secret: &corev1.SecretVolumeSource{SecretName: name}}}
}

func TestPods(t *testing.T) {
	projected := corev1.Volume{Name: "p", VolumeSource: corev1.VolumeSource{Projected: &corev1.ProjectedVolumeSource{
		Sources: []corev1.VolumeProjection{{Secret: &corev1.SecretProjection{LocalObjectReference: corev1.LocalObjectReference{Name: "stalwart-tls"}}}},
	}}}
	ix := Index{}
	ix.AddPods([]corev1.Pod{
		pod("stalwart-0", nil, ctrlRef("StatefulSet", "stalwart"), corev1.PodRunning, secretVol("stalwart-tls")),
		// two replicas of one Deployment: listed once
		pod("web-7d9f-a", map[string]string{"pod-template-hash": "7d9f"}, ctrlRef("ReplicaSet", "web-7d9f"), corev1.PodRunning, projected),
		pod("web-7d9f-b", map[string]string{"pod-template-hash": "7d9f"}, ctrlRef("ReplicaSet", "web-7d9f"), corev1.PodRunning, projected),
		pod("bare", nil, nil, corev1.PodPending, secretVol("stalwart-tls")),
		pod("backup-1", map[string]string{"batch.kubernetes.io/cronjob-name": "backup"}, ctrlRef("Job", "backup-29000"), corev1.PodRunning, secretVol("stalwart-tls")),
		// finished pods do not count
		pod("old", nil, ctrlRef("Job", "once"), corev1.PodSucceeded, secretVol("stalwart-tls")),
	})
	refs, _ := ix.For("mail/stalwart-tls")
	// workloads are sorted by name
	want := []string{"CronJob mail/backup", "Pod mail/bare", "StatefulSet mail/stalwart", "Deployment mail/web"}
	if got := names(refs); !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v want %v", got, want)
	}
}

func TestCephClusters(t *testing.T) {
	ix := Index{}
	ix.AddCephClusters([]unstructured.Unstructured{
		obj("ceph.rook.io/v1", "CephCluster", "rook-ceph", "rook-ceph", map[string]interface{}{
			"dashboard": map[string]interface{}{"enabled": true, "ssl": true, "sslCertificateRef": "lab-ceph-tls"},
		}),
		// dashboard without its own certificate: nothing
		obj("ceph.rook.io/v1", "CephCluster", "other", "ceph", map[string]interface{}{
			"dashboard": map[string]interface{}{"enabled": true},
		}),
	})
	refs, _ := ix.For("rook-ceph/lab-ceph-tls")
	if got := names(refs); !reflect.DeepEqual(got, []string{"CephCluster rook-ceph/rook-ceph"}) {
		t.Fatalf("expected the CephCluster, got %v", got)
	}
	if len(ix) != 1 {
		t.Fatalf("a cluster without sslCertificateRef must add nothing, got %v", ix)
	}
}

func TestCapAndIngress(t *testing.T) {
	ix := Index{}
	ix.AddIngress("Ingress", "web", "site", "site-tls", []string{"b.example", "a.example"})
	ix.AddIngress("Ingress", "web", "site", "site-tls", []string{"a.example"})
	ix.AddIngress("Ingress", "web", "none", "", nil)
	refs, n := ix.For("web/site-tls")
	if len(refs) != 1 || n != 0 || !reflect.DeepEqual(refs[0].Hosts, []string{"a.example", "b.example"}) {
		t.Fatalf("ingress merge: %+v %d", refs, n)
	}
	for i := 0; i < MaxPerSecret+5; i++ {
		ix.Add("web/many", Ref{Kind: "Pod", Name: "web/p" + string(rune('a'+i))})
	}
	refs, n = ix.For("web/many")
	if len(refs) != MaxPerSecret || n != 5 {
		t.Fatalf("cap: %d %d", len(refs), n)
	}
}
