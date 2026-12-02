local status = obj.status or {}
if not obj.metadata.generation or status.observedGeneration ~= obj.metadata.generation then
  return {status = "Progressing", message = "Waiting for KubeBlocks reconciliation"}
end
if status.phase == "Running" then
  return {status = "Healthy", message = "KubeBlocks cluster is Running"}
end
if status.phase == "Failed" or status.phase == "Abnormal" then
  return {status = "Degraded", message = "KubeBlocks reported a failure"}
end
if status.phase == "Stopped" then
  return {status = "Suspended", message = "KubeBlocks cluster is stopped"}
end
return {status = "Progressing", message = "Waiting for KubeBlocks cluster"}
