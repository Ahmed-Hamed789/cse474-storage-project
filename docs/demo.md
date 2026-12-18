# Live demonstration

Use a dedicated Minikube test cluster with no other users. Follow the [README](../README.md) first. Keep all forwarded ports private. Use Bash from the project root with jq, curl and the Python environment active. Leave room for the upload, replicas and repair copies. Never display a token or password to the audience.

## 1. Baseline and file upload

~~~bash
k() { kubectl -n dfs "$@"; }
k get pods
python infra/smoke.py
k port-forward svc/auth 18011:8000 >/dev/null & pa=$!
k port-forward svc/metadata 18012:8000 >/dev/null & pm=$!
k port-forward svc/grafana 3000:3000 >/dev/null & pg=$!
k port-forward pod/storage-0 18010:8000 >/dev/null & ps0=$!
a=http://127.0.0.1:18011
m=http://127.0.0.1:18012
until curl -fsS "$a/ready" && curl -fsS "$m/ready"; do sleep 2; done
work=$(mktemp -d)
echo 'CSE474 demonstration' > "$work/small.txt"
~~~

Expect 17 ready pods and a passing smoke test. In the private 18011 /docs page register a disposable account and copy its token. Open 18012 /docs, authorize, and use POST /files to upload small.txt. Expect a 201 response. Use that same bearer token below, without the Bearer prefix. Log in to Grafana on port 3000 as admin using GRAFANA_PASSWORD from the dfs-secrets Secret in a private terminal. Open Distributed Storage and select the last five minutes.

~~~bash
read -rs -p 'Disposable token: ' token; echo
api() { echo "Authorization: Bearer $token" | curl -fsS -H @- "$@"; }
truncate -s 209715200 "$work/demo.bin"
id=$(api -F "file=@$work/demo.bin" "$m/files" | jq -er .data.file_id)
chunk=$(api "$m/files/$id" | jq -er '.data.chunks[0].chunk_id')
api "$m/chunks/$chunk/replicas" | jq .data
~~~

## 2. Distribution and traffic

Point out the two names for the first chunk. Compare all three Chunks per node series. Request rate rises during the upload because Metadata sends each chunk to multiple nodes. An idle service can report zero errors.

## 3. Remove a replica and observe automatic repair

~~~bash
k scale statefulset/storage --replicas=2
k get pods -w
~~~

Press Ctrl+C after storage-2 disappears. Wait for Nodes UP to reach two, repair counts to increase and match, and pending tasks to reach zero. The registry needs time to declare a failure. Deleting a single pod can restart it too quickly. Check integrity while the third pod remains offline.

~~~bash
api "$m/chunks/$chunk/replicas" | jq .data
original=$(sha256sum "$work/demo.bin" | cut -d' ' -f1)
verify() { local got; got=$(api "$m/files/$id/download" | sha256sum | cut -d' ' -f1); test "$got" = "$original" && echo 'SHA-256 matches'; }
verify
~~~

Both surviving nodes should hold a replica and the digest should match.

## 4. Inject latency and errors

Test one rule at a time. Each download should match even when storage-0 fails because storage-1 has a good copy. A slow download can take several seconds. Clear the rules even if a test fails.

~~~bash
internal=$(k get secret dfs-secrets -o jsonpath='{.data.INTERNAL_TOKEN}' | base64 -d)
chaos() { echo "X-Internal-Token: $internal" | curl -fsS -H @- "$@"; }
c=http://127.0.0.1:18010/chaos
trap 'chaos -X DELETE "$c"; k scale sts/storage --replicas=3' EXIT
chaos --json '{"ms":50}' "$c/latency"
time verify
chaos -X DELETE "$c"
chaos --json '{"rate":1}' "$c/error-rate"
verify
chaos -X DELETE "$c"
k scale sts/storage --replicas=3
k rollout status sts/storage --timeout=180s
trap - EXIT
kill "$pa" "$pm" "$pg" "$ps0"
unset token internal
~~~

## 5. Pipeline evidence

In the private repository open Actions and a successful Storage pipeline main run. Show the five-service test matrix, Compose tests, image builds, package push, runner-local deployment, smoke check and release tag. On a later run show the previous release being checked first. If no run exists, present the workflow as code and explicitly mark hosted verification pending.

## 6. Scale Metadata

~~~bash
k scale deployment/metadata --replicas=4
k rollout status deployment/metadata
k get deployment metadata
k scale deployment/metadata --replicas=2
k rollout status deployment/metadata
~~~

Expect four ready replicas, then two. They share the same Metadata database.

## 7. Watch a container restart

~~~bash
k get pods | grep '^auth-'
k exec deploy/auth -- sh -c 'kill 1'
k get pods -w
~~~

The selected container restarts. Watch the restart count increase and readiness return, then press Ctrl+C.

## 8. Prove that readiness protects callers

~~~bash
k scale sts/postgres-auth --replicas=0
k get pods -w
~~~

When Auth shows 0/1, press Ctrl+C. Its Service should have no ready endpoints. The restart count should stay unchanged during this outage. Restore the database immediately.

~~~bash
k get endpoints auth
k scale sts/postgres-auth --replicas=1
k rollout status sts/postgres-auth --timeout=180s
k wait --for=condition=ready pod -l app=auth --timeout=180s
k get endpoints auth
python infra/smoke.py
~~~

Expect addresses again and a passing smoke test. Stop the Codespace at the end of the session.
