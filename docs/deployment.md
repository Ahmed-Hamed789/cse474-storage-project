# Minikube deployment

![Deployment flow](deployment-flowchart.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
flowchart TB
    Browser -->|Private forward| G[Grafana Service and pod]
    G --> P[Prometheus Service and pod]
    subgraph dfs[dfs namespace]
      API[ClusterIP Services] --> D[Auth, Metadata, Node Registry, Replication]
      D --> DB[Four PostgreSQL Services]
      DB --> ST[Four database StatefulSets]
      ST --> PV[One claim per database]
      D --> H[Headless storage Service]
      H --> SN[Storage StatefulSet with three pods]
      SN --> V[Per-pod volumes for SQLite and bytes]
      P -->|Scrape annotated pods every 2 seconds| D
      P -->|Scrape each node| SN
    end
    Client -->|Private forwards| API
~~~

</details>

The four application Deployments start with two replicas each. Eight application pods, four database pods, three storage pods and two monitoring pods give 17 ready pods. Prometheus discovers the 11 application and storage targets. ConfigMaps provision Grafana’s data source and dashboard. The generated admin password stays in a Kubernetes Secret.

A StatefulSet preserves each storage identity and claim across restarts. Scaling to two keeps the third claim, while a missed heartbeat triggers repair onto surviving nodes. Scaling back to three restores capacity. See the [demo](demo.md).
