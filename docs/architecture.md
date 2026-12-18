# How a file survives a node failure

![Architecture flow](architecture-flowchart.svg)

<details>
<summary>Editable Mermaid source</summary>

~~~text
flowchart LR
  N[Node Registry] -.- HDFS[HDFS heartbeat model]
  R[Replication] -.- Ceph[Ceph replica recovery]
  Client -->|Sign in| A[Auth]
  Client -->|File and bearer token| M[Metadata]
  M -->|Verify| A
  M -->|Plan placement| R[Replication]
  M -->|Read and write chunks| S[Storage nodes]
  S -->|Register and heartbeat| N[Node Registry]
  R -->|List healthy targets| N
  N -->|REST node-down event| R
  R -->|Read and replace locations| M
  R -->|Copy verified bytes| S
~~~

</details>

Metadata owns the ordering and location of chunks. It proxies the bytes, so its network capacity limits throughput. Node Registry owns liveness. A failed heartbeat can signal a partition as well as a crash. Replication must find an intact source and a distinct live destination before it can restore redundancy.

## Comparison

In [HDFS](https://hadoop.apache.org/docs/stable/hadoop-project-dist/hadoop-hdfs/HdfsDesign.html), the NameNode manages block locations and DataNodes send heartbeats. Here Metadata tracks locations, Node Registry detects failures, and Replication coordinates repairs. HDFS clients can transfer data directly to DataNodes. Our client uses Metadata for both upload and download.

[Ceph](https://docs.ceph.com/en/latest/architecture/) distributes replicas across devices and repairs placement after failure. This project uses a small registry and explicit HTTP copy requests. It does not implement Ceph’s CRUSH placement or distributed consensus. Three storage pods on one Minikube host demonstrate pod failure only. A host failure affects all three.

[Upload sequence](collaboration.md) · [Deployment](deployment.md)
