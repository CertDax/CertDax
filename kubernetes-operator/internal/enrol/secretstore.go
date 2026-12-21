package enrol

import (
	"context"
	"time"

	corev1 "k8s.io/api/core/v1"
	apierrors "k8s.io/apimachinery/pkg/api/errors"
	metav1 "k8s.io/apimachinery/pkg/apis/meta/v1"
	"k8s.io/apimachinery/pkg/types"
	"sigs.k8s.io/controller-runtime/pkg/client"
)

// SecretStore keeps the enrolment state in a Kubernetes Secret in the
// operator's own namespace, so it survives the pod being rescheduled.
// The Secret holds the operator's Vault token and client key: treat it
// like the API-key Secret next to it.
type SecretStore struct {
	Client    client.Client // must not be a cache-backed client (used before the manager starts)
	Namespace string
	Name      string
}

const storeTimeout = 15 * time.Second

func (s *SecretStore) Load() (map[string][]byte, error) {
	ctx, cancel := context.WithTimeout(context.Background(), storeTimeout)
	defer cancel()
	var sec corev1.Secret
	err := s.Client.Get(ctx, types.NamespacedName{Namespace: s.Namespace, Name: s.Name}, &sec)
	if apierrors.IsNotFound(err) {
		return map[string][]byte{}, nil
	}
	if err != nil {
		return nil, err
	}
	if sec.Data == nil {
		return map[string][]byte{}, nil
	}
	return sec.Data, nil
}

func (s *SecretStore) Save(data map[string][]byte) error {
	ctx, cancel := context.WithTimeout(context.Background(), storeTimeout)
	defer cancel()
	var sec corev1.Secret
	err := s.Client.Get(ctx, types.NamespacedName{Namespace: s.Namespace, Name: s.Name}, &sec)
	if apierrors.IsNotFound(err) {
		sec = corev1.Secret{
			ObjectMeta: metav1.ObjectMeta{
				Name:      s.Name,
				Namespace: s.Namespace,
				Labels: map[string]string{
					"app.kubernetes.io/managed-by": "certdax-operator",
					"app.kubernetes.io/component":  "enrolment-state",
				},
			},
			Type: corev1.SecretTypeOpaque,
			Data: data,
		}
		return s.Client.Create(ctx, &sec)
	}
	if err != nil {
		return err
	}
	sec.Data = data
	return s.Client.Update(ctx, &sec)
}
