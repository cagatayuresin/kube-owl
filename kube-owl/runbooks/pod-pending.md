# Pod Pending Durumu Teşhis Rehberi

## Belirtiler

Pod uzun süre `Pending` durumunda kalır ve çalışmaz.
`kubectl get pods` çıktısında STATUS: Pending görünür.

## Olası Nedenler

### 1. Yetersiz Kaynak (CPU/Bellek)
En yaygın neden. Cluster'da pod'un istediği kadar CPU veya bellek yoktur.

**Teşhis:**
```bash
kubectl describe pod <pod-name> -n <namespace>
```
Events bölümünde şu mesaj görünür:
```
Warning  FailedScheduling  0/3 nodes are available: 3 Insufficient cpu.
```

**Çözüm:**
- Pod'un `resources.requests` değerini düşür
- Cluster'a yeni node ekle
- Boş kaynak bulunan node'u kontrol et: `kubectl top nodes`

### 2. Taint / Toleration Uyumsuzluğu
Node'larda taint varsa pod bu node'lara schedule edilemez.

**Teşhis:**
```bash
kubectl describe node <node-name> | grep Taint
kubectl describe pod <pod-name> | grep -A5 Tolerations
```

**Çözüm:**
- Pod spec'ine uygun toleration ekle:
```yaml
tolerations:
  - key: "key1"
    operator: "Equal"
    value: "value1"
    effect: "NoSchedule"
```

### 3. NodeSelector / Affinity Kısıtı
Pod belirli label'a sahip node'a schedule edilmek istiyor ama böyle bir node yok.

**Teşhis:**
```bash
kubectl describe pod <pod-name> | grep -A10 "Node-Selectors"
kubectl get nodes --show-labels
```

**Çözüm:**
- `nodeSelector` veya `affinity` kurallarını gözden geçir
- Node'lara gerekli label'ı ekle (cluster yöneticisi): `kubectl label node <node> key=value`

### 4. PersistentVolumeClaim (PVC) Bağlanmıyor
Pod bir PVC bekliyor ama PVC henüz Bound değil.

**Teşhis:**
```bash
kubectl get pvc -n <namespace>
kubectl describe pvc <pvc-name>
```
PVC durumu `Pending` ise StorageClass sorunu olabilir.

**Çözüm:**
- StorageClass'ı kontrol et: `kubectl get storageclass`
- PVC'nin doğru StorageClass'ı kullandığından emin ol

### 5. Resource Quota Aşımı
Namespace'de kota dolmuş, yeni pod eklenemiyor.

**Teşhis:**
```bash
kubectl describe resourcequota -n <namespace>
```

**Çözüm:**
- Kullanılmayan pod/deployment'ları temizle
- Namespace kotasını artır (cluster yöneticisi)

## Teşhis Akışı

```
kubectl describe pod <pod-name>
       ↓
Events bölümünü incele
       ↓
┌─────────────────────────────────────────────────────────┐
│ "Insufficient cpu/memory"  → Kaynak yetersizliği        │
│ "didn't match node selectors" → NodeSelector sorunu     │
│ "had taints that the pod didn't tolerate" → Taint       │
│ "pod has unbound immediate PersistentVolumeClaims" → PVC│
│ "exceeded quota" → ResourceQuota                        │
└─────────────────────────────────────────────────────────┘
```

## Hızlı Kontrol Komutları

```bash
# Tüm namespace'lerde pending pod'lar
kubectl get pods -A --field-selector=status.phase=Pending

# Node kaynak kapasitesi
kubectl describe nodes | grep -A5 "Allocated resources"

# Namespace kaynak kotası
kubectl get resourcequota -A

# PVC durumu
kubectl get pvc -A
```
