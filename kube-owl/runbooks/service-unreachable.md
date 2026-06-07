# Service Erişilemiyor Teşhis Rehberi

## Belirtiler

- Uygulama başka bir servise erişemiyor
- `curl http://<service-name>:<port>` bağlantı hatası veriyor
- DNS çözümleme başarısız: `nslookup <service>` yanıt vermiyor
- Ingress üzerinden gelen istekler 502/503 hatası dönüyor

## Katmanlı Teşhis Yaklaşımı

Ağ sorunlarını katman katman aşağıdan yukarıya teşhis et:
**Pod → Service → Endpoint → DNS → Ingress**

---

## 1. Pod Sağlığını Kontrol Et

```bash
kubectl get pods -n <namespace> -l app=<label>
kubectl logs <pod-name> -n <namespace>
```

Pod'lar Running değilse önce pod sorununu çöz.

---

## 2. Service ve Endpoint Kontrolü

```bash
kubectl get svc -n <namespace>
kubectl describe svc <service-name> -n <namespace>
kubectl get endpoints <service-name> -n <namespace>
```

**Kritik kontrol:** `Endpoints` alanı boşsa (`<none>`) pod ile service arasında label eşleşmesi yoktur.

**Teşhis:**
```bash
# Service'in selector'ını gör
kubectl get svc <service-name> -o jsonpath='{.spec.selector}'

# Pod'ların label'larını gör
kubectl get pods -n <namespace> --show-labels
```

**Çözüm:** Service `selector` ile Pod `labels` eşleşmeli.
```yaml
# Service
spec:
  selector:
    app: my-app          # ← Bu

# Pod template
metadata:
  labels:
    app: my-app          # ← Bununla eşleşmeli
```

---

## 3. DNS Çözümleme Kontrolü

DNS sorunu olup olmadığını test et:
```bash
# Geçici debug pod'u başlat
kubectl run debug-pod --image=busybox --rm -it --restart=Never -- sh

# Pod içinde DNS testi
nslookup <service-name>.<namespace>.svc.cluster.local
nslookup kubernetes.default.svc.cluster.local
```

**CoreDNS kontrolü:**
```bash
kubectl get pods -n kube-system | grep coredns
kubectl logs -n kube-system -l k8s-app=kube-dns
```

CoreDNS pod'ları çalışmıyorsa DNS çözümleme yapılamaz.

---

## 4. NetworkPolicy Kontrolü

NetworkPolicy pod'lar arası trafiği engelliyor olabilir.
```bash
kubectl get networkpolicies -n <namespace>
kubectl describe networkpolicy <policy-name> -n <namespace>
```

**Yaygın hata:** Namespace'de çok kısıtlayıcı bir policy tüm gelen trafiği engelliyor.

**Test:** NetworkPolicy geçici olarak kaldırarak test et (staging'de).

---

## 5. Ingress Kontrolü

```bash
kubectl get ingress -n <namespace>
kubectl describe ingress <ingress-name> -n <namespace>
```

**502 Bad Gateway:** Backend pod'lar erişilemiyor.
**503 Service Unavailable:** Upstream yok (endpoint boş).
**504 Gateway Timeout:** Pod yanıt vermiyor.

```bash
# Ingress controller pod'larını kontrol et
kubectl get pods -n ingress-nginx
kubectl logs -n ingress-nginx -l app.kubernetes.io/name=ingress-nginx
```

---

## Port ve Protokol Uyumsuzluğu

```bash
# Service port → targetPort eşleşmesini kontrol et
kubectl get svc <service-name> -o yaml | grep -A10 ports
```

```yaml
ports:
  - port: 80           # Service portu (dışarıya)
    targetPort: 8080   # Pod'un dinlediği port ← Pod bu portu dinlemeli
    protocol: TCP
```

---

## Hızlı Kontrol Komutu Seti

```bash
# 1. Service ve endpoint durumu
kubectl get svc,endpoints -n <namespace>

# 2. Ingress durumu
kubectl get ingress -A

# 3. NetworkPolicy varlığı
kubectl get networkpolicies -A

# 4. CoreDNS sağlığı
kubectl get pods -n kube-system | grep dns

# 5. Pod label ve service selector karşılaştırması
kubectl get pods -n <namespace> --show-labels
kubectl get svc <svc> -o jsonpath='{.spec.selector}'
```

---

## Hata Senaryoları Özeti

| Hata | Olası Neden | Kontrol |
|------|------------|---------|
| Endpoint: `<none>` | Label eşleşmesi yok | `svc selector` ↔ `pod labels` |
| DNS çözümleme başarısız | CoreDNS çalışmıyor | `kubectl get pods -n kube-system` |
| 502 Bad Gateway | Backend pod unreachable | `kubectl get pods`, port kontrolü |
| 503 Service Unavailable | Endpoint yok | `kubectl get endpoints` |
| Bağlantı reddedildi | NetworkPolicy | `kubectl get networkpolicies` |
