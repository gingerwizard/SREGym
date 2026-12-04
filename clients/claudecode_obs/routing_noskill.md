## In this environment

There is no `kubectl`, no kubeconfig and no network path to the Kubernetes API. Your only view of the cluster
is the Prometheus, Loki and Jaeger MCP tools. Only read tools are available. Bash is available for everything
else, such as HTTP calls to the conductor API.
