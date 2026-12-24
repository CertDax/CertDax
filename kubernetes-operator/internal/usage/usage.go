// Package usage finds the Kubernetes objects that use a TLS secret, for the
// "Used by" column on the dashboard: Ingresses, Traefik IngressRoutes,
// Gateway API Gateways (listener certificateRefs) and the HTTPRoutes attached
// to those listeners, Rook CephClusters (dashboard certificate), and workloads
// whose pods mount the secret.
package usage

import (
	"sort"
	"strings"

	corev1 "k8s.io/api/core/v1"
	"k8s.io/apimachinery/pkg/apis/meta/v1/unstructured"
)

// Ref is one object that uses a secret.
type Ref struct {
	// Kind: Ingress, IngressRoute, Gateway, HTTPRoute, CephCluster,
	// Deployment, StatefulSet, DaemonSet, Job, CronJob, ReplicaSet or Pod.
	Kind string `json:"kind"`
	// Name: namespace/name.
	Name string `json:"name"`
	// Hosts: listener hostnames (Gateway) or route hostnames (HTTPRoute,
	// Ingress), when known.
	Hosts []string `json:"hosts,omitempty"`
}

// MaxPerSecret caps the list per secret (a wildcard listener can carry many
// routes); Truncated tells the dashboard how many were left out.
const MaxPerSecret = 25

// Index maps "namespace/secret" to the objects that use it.
type Index map[string][]Ref

// Add records ref for the secret, merging hosts when the same object is
// added twice.
func (ix Index) Add(secretKey string, ref Ref) {
	refs := ix[secretKey]
	for i := range refs {
		if refs[i].Kind == ref.Kind && refs[i].Name == ref.Name {
			refs[i].Hosts = mergeHosts(refs[i].Hosts, ref.Hosts)
			return
		}
	}
	ref.Hosts = mergeHosts(nil, ref.Hosts)
	ix[secretKey] = append(refs, ref)
}

// For returns the refs for a secret in a stable order (gateways and ingresses
// first, then routes, then workloads), capped at MaxPerSecret, plus how many
// were left out.
func (ix Index) For(secretKey string) ([]Ref, int) {
	refs := append([]Ref(nil), ix[secretKey]...)
	sort.SliceStable(refs, func(i, j int) bool {
		if a, b := kindOrder(refs[i].Kind), kindOrder(refs[j].Kind); a != b {
			return a < b
		}
		return refs[i].Name < refs[j].Name
	})
	if len(refs) > MaxPerSecret {
		return refs[:MaxPerSecret], len(refs) - MaxPerSecret
	}
	return refs, 0
}

func kindOrder(k string) int {
	switch k {
	case "Gateway", "Ingress", "IngressRoute":
		return 0
	case "HTTPRoute":
		return 1
	}
	return 2
}

func mergeHosts(a, b []string) []string {
	seen := map[string]bool{}
	var out []string
	for _, h := range append(append([]string(nil), a...), b...) {
		if h != "" && !seen[h] {
			seen[h] = true
			out = append(out, h)
		}
	}
	sort.Strings(out)
	return out
}

// ---------------------------------------------------------------- Gateway API

type listener struct {
	gateway  string // namespace/name
	name     string
	hostname string
	secrets  []string // namespace/name
}

// AddGateways indexes Gateways (gateway.networking.k8s.io) by the secrets in
// their listeners' certificateRefs, and HTTPRoutes by the listeners they
// attach to (parentRefs, narrowed by sectionName and by hostname overlap).
func (ix Index) AddGateways(gateways, routes []unstructured.Unstructured) {
	byGateway := map[string][]listener{}
	for _, gw := range gateways {
		gwKey := gw.GetNamespace() + "/" + gw.GetName()
		ls, _, _ := unstructured.NestedSlice(gw.Object, "spec", "listeners")
		for _, raw := range ls {
			l, ok := raw.(map[string]interface{})
			if !ok {
				continue
			}
			lis := listener{gateway: gwKey, name: str(l["name"]), hostname: str(l["hostname"])}
			refs, _, _ := unstructured.NestedSlice(l, "tls", "certificateRefs")
			for _, rr := range refs {
				r, ok := rr.(map[string]interface{})
				if !ok || str(r["group"]) != "" || (str(r["kind"]) != "" && str(r["kind"]) != "Secret") || str(r["name"]) == "" {
					continue
				}
				ns := str(r["namespace"])
				if ns == "" {
					ns = gw.GetNamespace()
				}
				key := ns + "/" + str(r["name"])
				lis.secrets = append(lis.secrets, key)
				host := lis.hostname
				if host == "" {
					host = "*"
				}
				ix.Add(key, Ref{Kind: "Gateway", Name: gwKey, Hosts: []string{host}})
			}
			byGateway[gwKey] = append(byGateway[gwKey], lis)
		}
	}

	for _, rt := range routes {
		routeKey := rt.GetNamespace() + "/" + rt.GetName()
		hosts, _, _ := unstructured.NestedStringSlice(rt.Object, "spec", "hostnames")
		parents, _, _ := unstructured.NestedSlice(rt.Object, "spec", "parentRefs")
		for _, rawP := range parents {
			p, ok := rawP.(map[string]interface{})
			if !ok {
				continue
			}
			if g := str(p["group"]); g != "" && g != "gateway.networking.k8s.io" {
				continue
			}
			if k := str(p["kind"]); k != "" && k != "Gateway" {
				continue
			}
			ns := str(p["namespace"])
			if ns == "" {
				ns = rt.GetNamespace()
			}
			section := str(p["sectionName"])
			for _, lis := range byGateway[ns+"/"+str(p["name"])] {
				if len(lis.secrets) == 0 || (section != "" && section != lis.name) {
					continue
				}
				matched, ok := Intersect(lis.hostname, hosts)
				if !ok {
					continue
				}
				for _, s := range lis.secrets {
					ix.Add(s, Ref{Kind: "HTTPRoute", Name: routeKey, Hosts: matched})
				}
			}
		}
	}
}

// Intersect reports whether a route with these hostnames attaches to a
// listener with this hostname (Gateway API rules: an empty hostname matches
// everything; "*.example.com" matches names below example.com), and which
// route hostnames match.
func Intersect(listenerHost string, routeHosts []string) ([]string, bool) {
	if len(routeHosts) == 0 {
		if listenerHost == "" {
			return nil, true
		}
		return []string{listenerHost}, true
	}
	if listenerHost == "" {
		return routeHosts, true
	}
	var out []string
	for _, h := range routeHosts {
		if hostMatch(listenerHost, h) {
			out = append(out, h)
		}
	}
	return out, len(out) > 0
}

func hostMatch(a, b string) bool {
	a, b = strings.ToLower(a), strings.ToLower(b)
	if a == b {
		return true
	}
	if strings.HasPrefix(a, "*.") && strings.HasSuffix(b, a[1:]) && len(b) > len(a)-1 {
		return true
	}
	if strings.HasPrefix(b, "*.") && strings.HasSuffix(a, b[1:]) && len(a) > len(b)-1 {
		return true
	}
	return false
}

// ---------------------------------------------------------------- Ingress

// AddIngress records a (Traefik or standard) ingress that names the secret.
func (ix Index) AddIngress(kind, namespace, name, secret string, hosts []string) {
	if secret == "" {
		return
	}
	ix.Add(namespace+"/"+secret, Ref{Kind: kind, Name: namespace + "/" + name, Hosts: hosts})
}

// ---------------------------------------------------------------- Rook Ceph

// AddCephClusters records Rook CephClusters whose dashboard serves the secret
// (spec.dashboard.sslCertificateRef, a Secret in the cluster's namespace).
// Rook loads it into the Ceph manager, so no pod mounts it.
func (ix Index) AddCephClusters(clusters []unstructured.Unstructured) {
	for _, c := range clusters {
		secret, _, _ := unstructured.NestedString(c.Object, "spec", "dashboard", "sslCertificateRef")
		if secret == "" {
			continue
		}
		ix.Add(c.GetNamespace()+"/"+secret, Ref{Kind: "CephCluster", Name: c.GetNamespace() + "/" + c.GetName()})
	}
}

// ---------------------------------------------------------------- workloads

// AddPods records, per mounted secret, the workload that owns each pod
// (Deployment for a ReplicaSet with a pod-template-hash, otherwise the
// controlling owner, otherwise the pod itself). Finished pods are skipped.
func (ix Index) AddPods(pods []corev1.Pod) {
	for i := range pods {
		pod := &pods[i]
		if pod.Status.Phase == corev1.PodSucceeded || pod.Status.Phase == corev1.PodFailed {
			continue
		}
		owner := Owner(pod)
		for _, s := range mountedSecrets(pod) {
			ix.Add(pod.Namespace+"/"+s, owner)
		}
	}
}

// Owner is the workload a pod belongs to.
func Owner(pod *corev1.Pod) Ref {
	for _, o := range pod.OwnerReferences {
		if o.Controller == nil || !*o.Controller {
			continue
		}
		if o.Kind == "ReplicaSet" {
			if h := pod.Labels["pod-template-hash"]; h != "" && strings.HasSuffix(o.Name, "-"+h) {
				return Ref{Kind: "Deployment", Name: pod.Namespace + "/" + strings.TrimSuffix(o.Name, "-"+h)}
			}
		}
		if o.Kind == "Job" {
			// A Job from a CronJob is named <cronjob>-<schedule time>
			if cj := pod.Labels["batch.kubernetes.io/cronjob-name"]; cj != "" {
				return Ref{Kind: "CronJob", Name: pod.Namespace + "/" + cj}
			}
		}
		return Ref{Kind: o.Kind, Name: pod.Namespace + "/" + o.Name}
	}
	return Ref{Kind: "Pod", Name: pod.Namespace + "/" + pod.Name}
}

func mountedSecrets(pod *corev1.Pod) []string {
	var out []string
	for _, v := range pod.Spec.Volumes {
		if v.Secret != nil && v.Secret.SecretName != "" {
			out = append(out, v.Secret.SecretName)
		}
		if v.Projected != nil {
			for _, src := range v.Projected.Sources {
				if src.Secret != nil && src.Secret.Name != "" {
					out = append(out, src.Secret.Name)
				}
			}
		}
	}
	return out
}

func str(v interface{}) string {
	s, _ := v.(string)
	return s
}
