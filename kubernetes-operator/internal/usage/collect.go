// Collectors that read the cluster for the usage index. They live here, not
// in package main, because the image builds ./main.go on its own.
package usage

import (
	"context"
	"sort"

	corev1 "k8s.io/api/core/v1"
	"k8s.io/apimachinery/pkg/apis/meta/v1/unstructured"
	"k8s.io/apimachinery/pkg/runtime/schema"
	"sigs.k8s.io/controller-runtime/pkg/client"

	certdaxv1alpha1 "github.com/certdax/kubernetes-operator/api/v1alpha1"
)

// listGatewayAPI lists a Gateway API kind, preferring v1 and falling back to
// v1beta1 for older installs. A missing CRD or missing RBAC gives nil.
func listGatewayAPI(ctx context.Context, r client.Reader, kind string) []unstructured.Unstructured {
	for _, v := range []string{"v1", "v1beta1"} {
		l := &unstructured.UnstructuredList{}
		l.SetGroupVersionKind(schema.GroupVersionKind{Group: "gateway.networking.k8s.io", Version: v, Kind: kind + "List"})
		if err := r.List(ctx, l); err == nil {
			return l.Items
		}
	}
	return nil
}

// CollectGateways adds Gateways (listener certificateRefs) and the
// HTTPRoutes attached to those listeners to the index.
func CollectGateways(ctx context.Context, r client.Reader, ix Index) {
	gateways := listGatewayAPI(ctx, r, "Gateway")
	if len(gateways) == 0 {
		return
	}
	ix.AddGateways(gateways, listGatewayAPI(ctx, r, "HTTPRoute"))
}

// CollectCephClusters adds Rook CephClusters whose dashboard uses a secret.
// Without Rook (no CRD) or without RBAC nothing is added.
func CollectCephClusters(ctx context.Context, r client.Reader, ix Index) {
	l := &unstructured.UnstructuredList{}
	l.SetGroupVersionKind(schema.GroupVersionKind{Group: "ceph.rook.io", Version: "v1", Kind: "CephClusterList"})
	if err := r.List(ctx, l); err != nil {
		return
	}
	ix.AddCephClusters(l.Items)
}

// CollectPods adds the workloads whose pods mount a managed secret. Only
// the namespaces that hold managed secrets are listed.
func CollectPods(ctx context.Context, r client.Reader, certs []certdaxv1alpha1.CertDaxCertificate, ix Index) {
	seen := map[string]bool{}
	for _, c := range certs {
		ns := c.Spec.SecretNamespace
		if ns == "" {
			ns = c.Namespace
		}
		seen[ns] = true
	}
	namespaces := make([]string, 0, len(seen))
	for ns := range seen {
		namespaces = append(namespaces, ns)
	}
	sort.Strings(namespaces)
	for _, ns := range namespaces {
		var pods corev1.PodList
		if err := r.List(ctx, &pods, client.InNamespace(ns)); err != nil {
			continue
		}
		ix.AddPods(pods.Items)
	}
}
