# Kubernetes házi feladat (kqw253)

## 1. Alkalmazás áttekintése

A feladatban egy kétrétegű webalkalmazást raktam össze Kubernetes klaszterben, HPA skálázással és Helm csomagolással. Minden erőforrás a `kqw253` namespace-ben fut.

Komponensek:
- **Nginx frontend (`nginx-frontend`):** hivatalos `nginx:alpine` image, kiszolgálja az `index.html` oldalt és reverse proxyként továbbítja az API hívásokat (`/api/message`, `/api/info`, `/api/compute`, `/health`) a backend Service-nek. A konfig és a HTML ConfigMapből jön.
- **Python backend (`python-backend`):** Flask alkalmazás (`APP_MODE=server`, 5000-es port), ami a 4 végpontot kezeli (`/api/compute` prímszámokat számol max. 15 mp-ig). Alapból 2 replika fut, a HPA 2 és 5 között skálázza.
- **Python terhelésgenerátor (`python-load-generator`):** ugyanazt a Docker image-et használja, mint a backend, csak `APP_MODE=load-generator` módban. ConfigMapből olvasott paraméterekkel küld párhuzamos kéréseket a backend Service `/api/compute` végpontjára.

## 2. Architektúra

![Architektúra UML](screenshots/architecture.png)

## 3. Docker image létrehozása

A backend és a load generator közös image-et használ (`python-app/Dockerfile`), a módot az `APP_MODE` környezeti változó dönti el.

```bash
cd python-app
docker build -t felixfogarasi/python-homework:1.0 .
docker push felixfogarasi/python-homework:1.0
```

A rolling update teszthez a `/api/message` szövegének és a verziónak a módosítása után elkészült a `2.0`-s tag is:

```bash
docker build -t felixfogarasi/python-homework:2.0 .
docker push felixfogarasi/python-homework:2.0
```

## 4. Kubernetes telepítés

A Helm előtt külön YAML manifestekkel telepítettem az alkalmazást a `k8s/` mappából. A backend belső `ClusterIP` Service-e az `5001`-es porton érhető el (`http://python-backend:5001`), a frontend `NodePort` Service-e pedig a `31942`-es porton.

```bash
kubectl create namespace kqw253
kubectl apply -f k8s/
kubectl get all,hpa -n kqw253
```

## 5. Terhelésgenerálás

A `python-load-generator` a `load-generator-config` ConfigMap értékeit kapja meg `envFrom`-mal:
- `BACKEND_URL`: backend Service címe (`http://python-backend:5001`)
- `REQUEST_INTERVAL`: várakozás két kérés-köteg között (alapból `1` mp)
- `COMPUTE_DURATION`: egy számítás hossza (alapból `5` mp)
- `CONCURRENT_REQUESTS`: egyszerre indított kérések száma (alapból `3`)

ConfigMap módosítás után újra kell indítani a Deploymentet, mert a környezeti változók nem frissülnek maguktól futó konténerben:

```bash
kubectl apply -f k8s/load-generator-configmap.yaml
kubectl rollout restart deployment/python-load-generator -n kqw253
```

Tesztelt terhelési szintek:
- Alacsony: interval `10`, duration `0.5`, concurrent `1` -> alacsony CPU (~1%), 2 replika.
- Közepes: interval `2`, duration `5`, concurrent `3` -> emelkedő CPU.
- Magas: interval `1`, duration `10`, concurrent `10` -> magas CPU (437%/50%), HPA 5 replikáig skálázott.

## 6. Erőforrás-kezelés

Beállított request / limit értékek:
- `python-backend`: CPU `100m` / `500m`, RAM `128Mi` / `256Mi`
- `nginx-frontend`: CPU `50m` / `250m`, RAM `64Mi` / `128Mi`
- `python-load-generator`: CPU `50m` / `200m`, RAM `64Mi` / `128Mi`

Monitorozás: `kubectl top pods -n kqw253` és `kubectl top nodes`.

Kérdések:
1. **CPU request vs. limit:** A request a garantált minimum, ami alapján a Kubernetes elhelyezi a Podot egy node-on; a limit pedig a felső korlát, amennyinél többet a konténer nem használhat.
2. **CPU limit túllépése:** A konténert lefojtja a rendszer (CPU throttling), szóval lassabban fog futni, de nem lövi ki.
3. **Memória limit túllépése:** A Linux OOM killer azonnal leállítja a konténert (`OOMKilled`), majd a Kubernetes újraindítja.
4. **Miért kell CPU request a HPA-hoz:** A HPA százalékos célja a requesthez képest számolódik. Ha nincs megadva CPU request, nem tud százalékot számolni (`<unknown>`) és nem skáláz.
5. **Melyik komponens fogyasztja a legtöbb CPU-t:** A `python-backend`, mert az végzi a prímszám-számítást (a mérésnél 209m–501m között mozgott, az Nginx és a load generator csak ~0–1m volt).

## 7. HPA

A `python-hpa` (`autoscaling/v2`) a `python-backend` Deploymentet skálázza `minReplicas: 2` és `maxReplicas: 5` között, `50%` CPU célértékkel.

**Kapcsolat a CPU request, a kihasználtság és a skálázás között:** A `100m` CPU requesthez képest az 50%-os cél átlagosan `50m`/Pod. Ha a Podok átlagos terhelése e fölé megy, a HPA növeli a replikaszámot (legfeljebb 5-ig). Ha a terhelés visszaesik, a Kubernetes kb. 5 perces stabilizációs ablak után visszaskáláz 2 replikára.

Kísérletek eredménye:
- **A (minimum):** alacsony terhelésnél 1% CPU mellett 2 replika futott.
- **B (scale up):** magas terhelésnél 437%/50% CPU mellett 2 -> 4 -> 5 replikára skálázott, 5 fölé nem ment.
- **C (scale down):** terhelés leállítása után (1%/50% CPU) ~5 perc elteltével visszaállt 2 replikára.

## 8. Hibatűrés

Manuálisan töröltem egy `python-backend` Podot, majd az `nginx-frontend` Podot (`kubectl delete pod ... -n kqw253`). A Kubernetes mindkettő helyett pár másodperc alatt létrehozott egy újat, a backend pedig a törlés közben is végig elérhető maradt.

Kérdések:
- **Deployment szerepe:** Leírja az alkalmazás kívánt állapotát (image, replikaszám), kezeli a ReplicaSeteket és a rolling update-eket.
- **ReplicaSet szerepe:** Figyeli, hogy mindig pontosan a kívánt számú Pod fusson; ha egy kiesik, rögtön indít helyette újat.
- **Service szerepe:** Fix belső IP-t és DNS-nevet ad a változó Podok elé, és elosztja köztük a forgalmat.
- **Miért nem törik el az app Pod törlésnél:** Mert a ReplicaSet azonnal pótolja a törölt Podot, a Service pedig csak az egészséges Podokra irányítja a kéréseket.
- **Mi történik a HPA replikaszámmal Python Pod törléskor:** Nem változik, mert a HPA a kívánt replikaszámot tartja, a kieső Podot pedig a ReplicaSet automatikusan pótolja (max. akkor skálázna fel átmenetileg, ha a maradék Podok CPU-ja közben megugrik).

## 9. Helm

A teljes alkalmazás a `helm/webapp/` mappában lévő `kqw253HW` nevű Helm chartba lett csomagolva, minden fő paraméter a `values.yaml`-ből állítható.

Telepítés / frissítés egy paranccsal:
```bash
./deploy.sh
```

Ellenőrzés és eltávolítás:
```bash
helm lint ./helm/webapp
helm template webapp ./helm/webapp --namespace kqw253
helm list -n kqw253
helm status webapp -n kqw253
helm get values webapp -n kqw253
helm uninstall webapp -n kqw253
```

**Mi törlődik `helm uninstall`-nál és mi lesz a namespace-szel:** A chart által létrehozott összes erőforrás (Deploymentek, Podok, Service-ek, ConfigMapek, HPA) és a Helm release törlődik, viszont maga a `kqw253` namespace megmarad (`Active`), mert azt a `--create-namespace` hozta létre, nem a chart template-jei. Ezután a `./deploy.sh`-val gond nélkül újratelepíthető.

## 10. Teszteredmények és képernyőképek

**Nginx frontend és `/api/message` válasz:**
![Nginx frontend](<screenshots/Képernyőkép 2026-12-14 122328.png>)

**Load balancing (`/api/info` több különböző backend hostname-mel):**
![Load balancing](<screenshots/Képernyőkép 2026-12-14 122508.png>)

**HPA Experiment A (alacsony terhelés, 2 replika):**
![Experiment A](<screenshots/Képernyőkép 2026-12-14 125712.png>)

**CPU-fogyasztás magas terhelés alatt (`kubectl top pods`):**
![Magas CPU](<screenshots/Képernyőkép 2026-12-14 130332.png>)

**HPA Experiment B (felskálázás 5 replikára):**
![Experiment B](<screenshots/Képernyőkép 2026-12-14 130410.png>)

**HPA Experiment C (visszaskálázás 2 replikára):**
![Experiment C](<screenshots/Képernyőkép 2026-12-14 131157.png>)

**Hibatűrés – Python Pod törlése és újraépülése:**
![Python recovery](<screenshots/Képernyőkép 2026-12-14 131913.png>)

**Hibatűrés – Nginx Pod törlése, újraépülése és ellenőrzése:**
![Nginx recovery](<screenshots/Képernyőkép 2026-12-14 133349.png>)
![Nginx HTTP 200](<screenshots/Képernyőkép 2026-12-14 133359.png>)

**Nginx ConfigMap frissítés (`Updated v2`):**
![Nginx update](<screenshots/Képernyőkép 2026-12-14 133609.png>)

**Python alkalmazás rolling update (`1.0` -> `2.0`):**
![Python rolling update](<screenshots/Képernyőkép 2026-12-14 134130.png>)
![Python v2 válasz](<screenshots/Képernyőkép 2026-12-14 134226.png>)

**Helm lint:**
![Helm lint](<screenshots/Képernyőkép 2026-12-14 135526.png>)

**Helm telepítés (`./deploy.sh`) és ellenőrzés:**
![Helm install](<screenshots/Képernyőkép 2026-12-14 135706.png>)
![Helm status](<screenshots/Képernyőkép 2026-12-14 135732.png>)

**Helm upgrade (`REQUEST_INTERVAL: "2"`):**
![Helm upgrade](<screenshots/Képernyőkép 2026-12-14 140508.png>)

**Helm uninstall, namespace megmaradása és újratelepítés:**
![Helm uninstall](<screenshots/Képernyőkép 2026-12-14 140752.png>)
