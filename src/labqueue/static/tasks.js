const taskPage = byId("tasks-page");
const detailId = taskPage.dataset.taskId;
const taskPath = detailId ? `/api/tasks/${encodeURIComponent(detailId)}` : "/api/tasks";
const snapshotScope = taskPage.dataset.snapshotScope;
const versionKey = `labqueue.task-version.${snapshotScope}`;
const pendingKey = `labqueue.cancel-requests.${snapshotScope}`;
const cancelLabels = {
  unknown: "取消结果未知，可刷新核对或主动封存旧请求。",
  processing: "取消请求已受理，正在处理。",
  sealed: "旧取消请求已封存。",
  ineligible: "该请求未能取消任务。",
  cancelled: "取消请求已生效。",
};
const taskFeedback = byId("tasks-feedback");
const taskResults = byId("task-results");
const refreshButton = byId("refresh-tasks");
const waitingReasons = {
  gpu_busy: "两张模拟 GPU 均被占用或已保留。",
  gpu_monitoring_failed: "模拟 GPU 监测失败，暂停派发。",
  gpu_observation_expired: "模拟 GPU 观测已过期，暂停派发。",
  gpu_visibility_unknown: "模拟 GPU 占用状态待确认。",
  requeue_required: "有更早的任务需先按原序回队。",
  requeue_pending: "正在核对回队结果，暂缓派发。",
  cancellation_recovery: "正在核对取消结果，暂缓派发。",
  waiting_dispatch: "等待调度。",
};
const monitoringReasons = ["gpu_monitoring_failed", "gpu_observation_expired", "gpu_visibility_unknown"];
const decimalVersion = /^(?:0|[1-9][0-9]*)$/;
const taskUuid = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
const utcTime = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$/;
let versionFloor = "0";
let displayedVersion = null;
let lastRequest = 0;
let reportedRequest = 0;
let sessionValid = true;
let sessionCheck = null;
let pageSuspended = false;
let readEpoch = 0;
let cancelControls = [];
let displayedPending = "";

class VersionCoordinationError extends Error {}

function isDecimal(value) {
  return typeof value === "string" && value === value.trim() && decimalVersion.test(value);
}

function earlierVersion(version, other) {
  return version.length === other.length ? version < other : version.length < other.length;
}

function isCancellationFact(fact) {
  return fact && typeof fact === "object" && !Array.isArray(fact)
    && typeof fact.request_id === "string" && taskUuid.test(fact.request_id)
    && Object.hasOwn(cancelLabels, fact.state)
    && (fact.reason === undefined || fact.reason === null
      || (fact.state === "ineligible" && ["past_cutoff", "start_unverified"].includes(fact.reason)));
}

function validAdditionalReasons(task) {
  const extra = task.additional_waiting_reasons;
  if (extra === undefined) return true;
  if (!Array.isArray(extra) || !extra.length) return false;
  // 回队核对期间可同时存在本任务的取消阻断和一种监测异常。
  if (task.waiting_reason === "requeue_pending") {
    if (extra[0] === "cancellation_recovery") {
      return task.status === "admitted" && !task.can_cancel
        && (extra.length === 1 || (extra.length === 2 && monitoringReasons.includes(extra[1])));
    }
  } else if (task.status !== "admitted" || task.waiting_reason !== "cancellation_recovery") {
    return false;
  }
  return extra.length === 1 && monitoringReasons.includes(extra[0]);
}

function isTaskView(task) {
  if (!task || typeof task !== "object" || Array.isArray(task)
      || typeof task.task_id !== "string" || !taskUuid.test(task.task_id)
      || typeof task.name !== "string" || task.name.length === 0
      || !isDecimal(task.enqueue_seq) || task.enqueue_seq === "0"
      || typeof task.queued_at !== "string" || !utcTime.test(task.queued_at)
      || !Number.isFinite(Date.parse(task.queued_at))
      || typeof task.status !== "string" || !task.status.trim()
      || (task.failure_reason !== undefined
          && (task.status !== "failed" || task.failure_reason !== "oom"))
      || (task.allocation_unresolved !== undefined && (task.allocation_unresolved !== true
          || task.execution_fact !== undefined || task.reconciliation_pending !== undefined || task.can_cancel))
      || (["admitted", "running"].includes(task.status)
          !== (task.execution_fact !== undefined || task.allocation_unresolved === true))
      || (task.execution_fact !== undefined
          && (!["unknown", "not_started", "started"].includes(task.execution_fact)
            || typeof task.reconciliation_pending !== "boolean"
            || (task.execution_fact === "started" && task.status !== "running")
            || (task.execution_fact === "not_started" && task.status !== "admitted")
            || (task.execution_fact !== "not_started" && task.can_cancel)))
      || (task.reconciliation_pending !== undefined && task.execution_fact === undefined)
      || typeof task.can_cancel !== "boolean"
      || !validAdditionalReasons(task)
      || (task.can_cancel && !["queued", "admitted"].includes(task.status))
      || (task.cancellation !== undefined && (!isCancellationFact(task.cancellation)
          || (task.cancellation.reason === "past_cutoff" && task.can_cancel)))) {
    return false;
  }
  if (task.status === "queued") {
    return Number.isSafeInteger(task.queue_position) && task.queue_position > 0
      && typeof task.waiting_reason === "string" && Object.hasOwn(waitingReasons, task.waiting_reason);
  }
  if (task.status === "admitted" && task.waiting_reason !== null) {
    return task.queue_position === null && (monitoringReasons.includes(task.waiting_reason)
      || task.waiting_reason === "requeue_pending"
      || (task.waiting_reason === "cancellation_recovery" && !task.can_cancel));
  }
  return task.queue_position === null && task.waiting_reason === null;
}

function readTaskRows(snapshot) {
  if (!isDecimal(snapshot?.snapshot_version)) throw new Error("Invalid snapshot version");
  if (detailId) {
    if (isTaskView(snapshot.task) && snapshot.task.task_id === detailId
        && (snapshot.output_id === undefined
          || (typeof snapshot.output_id === "string" && taskUuid.test(snapshot.output_id)))) {
      return [snapshot.task];
    }
  } else if (Array.isArray(snapshot.tasks) && snapshot.tasks.every(isTaskView)) {
    return snapshot.tasks;
  }
  throw new Error("Incomplete task snapshot");
}

function invalidateTaskSession() {
  sessionValid = false;
  displayedVersion = null;
  taskResults.replaceChildren();
  refreshButton.disabled = true;
  taskFeedback.textContent = "会话已失效，请刷新页面继续。";
}

function checkTaskSession() {
  if (sessionValid && !document.cookie.split(";").some(
    (cookie) => cookie.trim() === `labqueue_view_scope=${snapshotScope}`,
  )) {
    invalidateTaskSession();
  }
  return sessionValid;
}

function disableDetailAction(control) {
  // 浏览器会在禁用当前按钮时移走焦点，先把它交给本任务的状态行。
  if (document.activeElement === control && !pageSuspended && document.hasFocus()) {
    byId("detail-task-status").focus();
  }
  control.disabled = true;
}

function markLastConfirmed(message) {
  for (const control of cancelControls) {
    if (detailId) disableDetailAction(control);
    else control.hidden = true;
  }
  taskFeedback.textContent = displayedVersion === null ? message : `上次确认。${message}`;
}

function pendingRequests() {
  return accessVersionStorage(() => {
    const entries = JSON.parse(localStorage.getItem(pendingKey) || "{}");
    if (!entries || typeof entries !== "object" || Array.isArray(entries)
        || Object.entries(entries).some(([task, id]) => !taskUuid.test(task) || !taskUuid.test(id))) {
      throw new Error("Invalid cancellation tracking data");
    }
    return entries;
  });
}

function accessVersionStorage(operation) {
  try {
    return operation();
  } catch {
    throw new VersionCoordinationError("请允许访问浏览器本地存储，以核对任务版本。");
  }
}

function withVersionFloor(useFloor) {
  if (!navigator.locks?.request) {
    throw new VersionCoordinationError("当前浏览器需要支持 Web Locks 才能核对任务版本。");
  }
  // Web Locks 将不同页面的读取、比较和持久写入串成同一临界区。
  return navigator.locks.request(versionKey, () => {
    if (!checkTaskSession() || pageSuspended) return;
    const stored = accessVersionStorage(() => localStorage.getItem(versionKey));
    if (stored !== null && !isDecimal(stored)) {
      throw new VersionCoordinationError("无法核对本地任务版本，请重新登录。");
    }
    if (stored !== null && earlierVersion(versionFloor, stored)) versionFloor = stored;
    if (displayedVersion !== null && earlierVersion(displayedVersion, versionFloor)) {
      markLastConfirmed("已有更新，请刷新此页。");
    }
    useFloor?.(stored);
  });
}

function taskCard(task, outputId) {
  const card = document.createElement("article");
  const heading = document.createElement("h3");
  const name = /[^\p{White_Space}\p{Default_Ignorable_Code_Point}\p{Cc}]/u.test(task.name)
    ? task.name : `任务 ${task.task_id}`;
  if (detailId) {
    heading.textContent = name;
  } else {
    const link = document.createElement("a");
    link.href = `/tasks/${encodeURIComponent(task.task_id)}`;
    link.textContent = name;
    heading.append(link);
  }
  const queued = task.status === "queued";
  const status = document.createElement("p");
  if (detailId) {
    status.id = "detail-task-status";
    status.tabIndex = -1;
  }
  if (queued) status.textContent = `排队中 · 全局队位 ${task.queue_position}`;
  else if (task.status === "admitted") status.textContent = "已获准";
  else if (task.status === "running") status.textContent = "运行中";
  else if (task.status === "completed") status.textContent = "已完成";
  else if (task.status === "cancelled") status.textContent = "已取消";
  else if (task.status === "failed") {
    status.textContent = task.failure_reason === "oom"
      ? "失败 · GPU 显存不足（OOM）" : "失败 · 模拟执行方未提供具体原因";
  } else status.textContent = "已离开队列";
  if (task.allocation_unresolved) status.textContent = "当前 GPU 领取待核对";
  else if (task.execution_fact === "unknown") status.textContent = "启动事实待核对 · 原卡保留";
  else if (task.reconciliation_pending && task.execution_fact === "not_started") {
    status.textContent = "已核实尚未启动 · 原卡保留";
  } else if (task.execution_fact === "started") {
    status.textContent = "运行中 · 已过取消截止点";
  }
  card.append(heading, status);
  const verifiedAdmission = task.status === "admitted" && task.execution_fact === "not_started";
  const showObservation = verifiedAdmission && monitoringReasons.includes(task.waiting_reason);
  if (queued || showObservation || task.waiting_reason === "requeue_pending"
      || task.waiting_reason === "cancellation_recovery") {
    const reason = document.createElement("p");
    const appendRetention = verifiedAdmission && !task.reconciliation_pending;
    reason.textContent = waitingReasons[task.waiting_reason] + (appendRetention ? " 原卡保留。" : "");
    card.append(reason);
    for (const code of task.additional_waiting_reasons ?? []) {
      const extra = document.createElement("p");
      extra.textContent = waitingReasons[code];
      card.append(extra);
    }
  }
  const registration = document.createElement("p");
  const confirmedAt = task.queued_at.replace("T", " ").replace(/(?:\.\d+)?Z$/, " UTC");
  const confirmation = `确认时间 ${confirmedAt}`;
  registration.textContent = `入队序号 ${task.enqueue_seq} · ${confirmation}`;
  card.append(registration);
  if (task.cancellation) {
    const notice = document.createElement("p");
    notice.textContent = task.cancellation.reason === "past_cutoff"
      ? "启动已确认，已过取消截止点。本次未取消任务。"
      : task.cancellation.reason === "start_unverified"
        ? (task.execution_fact === "unknown" || task.allocation_unresolved
          ? "本次未取消，启动事实待核对。" : "本次未取消，裁决时启动事实待核对。")
        : cancelLabels[task.cancellation.state];
    card.append(notice);
  }
  if (detailId) addCancelControl(card, task);
  else if (task.can_cancel && (!task.cancellation
      || ["sealed", "ineligible"].includes(task.cancellation.state))) {
    const cancelLink = document.createElement("a");
    cancelLink.href = `/tasks/${encodeURIComponent(task.task_id)}`;
    cancelLink.textContent = "前往详情取消";
    card.append(cancelLink);
    cancelControls.push(cancelLink);
  }
  if (outputId) addOutputControl(card, outputId);
  return card;
}

function addCancelControl(card, task) {
  const fact = task.cancellation;
  const seal = fact?.state === "unknown";
  if (!seal && (!task.can_cancel || (fact && !["sealed", "ineligible"].includes(fact.state)))) return;
  const button = document.createElement("button");
  button.type = "button";
  button.id = seal ? "seal-cancel-request" : "cancel-task";
  button.textContent = seal ? "核对并封存旧取消请求" : "取消任务";
  card.append(button);
  cancelControls.push(button);
  button.addEventListener("click", async () => {
    if (button.disabled || taskResults.hidden || !checkTaskSession()) return;
    const prompt = seal
      ? `核对「${task.name}」的旧取消请求？未受理的请求将被封存；已受理的请求会保留处理结果或继续处理。`
      : `确认取消任务「${task.name}」？仅在启动尚未确认时可取消。`;
    if (!window.confirm(prompt)) return;
    const epoch = readEpoch;
    let id;
    try {
      await withVersionFloor(() => {
        if (button.disabled || !taskResults.contains(card) || epoch !== readEpoch) return;
        const pending = pendingRequests();
        if (pending[detailId] !== fact?.request_id) {
          markLastConfirmed("取消请求已变化，请刷新核对。");
          return;
        }
        id = seal ? fact.request_id : crypto.randomUUID();
        pending[detailId] = id;
        accessVersionStorage(() => localStorage.setItem(pendingKey, JSON.stringify(pending)));
        disableDetailAction(button);
        taskFeedback.textContent = "正在核对取消请求。";
      });
      if (!id || epoch !== readEpoch || !checkTaskSession()) return;
      const receipt = await request(`${taskPath}/cancellations/${id}${seal ? "/seal" : ""}`, {
        method: "POST", headers: sessionHeaders,
      });
      let matched = false;
      await withVersionFloor(() => {
        if (epoch !== readEpoch || receipt?.request_id !== id || receipt.task_id !== detailId
            || !isCancellationFact(receipt) || !isDecimal(receipt.snapshot_version)) return;
        if (earlierVersion(versionFloor, receipt.snapshot_version)) {
          accessVersionStorage(() => localStorage.setItem(versionKey, receipt.snapshot_version));
          versionFloor = receipt.snapshot_version;
        }
        if (pendingRequests()[detailId] !== id) {
          if (displayedVersion !== null && earlierVersion(displayedVersion, versionFloor)) {
            markLastConfirmed("已有更新，请刷新此页。");
          }
          return;
        }
        markLastConfirmed("已收到取消回执，正在核对完整任务。");
        matched = true;
      });
      if (matched) await refreshTasks();
    } catch (error) {
      if (error.status === 401 || error.status === 403) invalidateTaskSession();
      else if (epoch === readEpoch && checkTaskSession() && taskResults.contains(card)) {
        markLastConfirmed("取消结果尚待核对，请刷新此页。");
      }
    }
  });
}

function addOutputControl(card, outputId) {
  const button = document.createElement("button");
  const feedback = document.createElement("p");
  feedback.setAttribute("role", "status");
  button.type = "button";
  button.id = "read-private-output";
  button.textContent = "读取私有输出";
  card.append(button, feedback);
  button.addEventListener("click", async () => {
    if (!checkTaskSession() || taskResults.hidden || button.disabled) return;
    const epoch = readEpoch;
    button.disabled = true;
    feedback.textContent = "正在读取私有输出。";
    try {
      const output = await request(`${taskPath}/outputs/${encodeURIComponent(outputId)}`, {
        headers: sessionHeaders,
      });
      if (sessionCheck) await sessionCheck;
      if (epoch !== readEpoch || !checkTaskSession() || !taskResults.contains(card)) return;
      if (typeof output?.text !== "string") throw new Error("Invalid task output");
      const content = document.createElement("pre");
      content.textContent = output.text;
      feedback.textContent = "已读取私有输出。";
      card.append(content);
    } catch (error) {
      if (epoch !== readEpoch) return;
      if (error.status === 401 || error.status === 403) invalidateTaskSession();
      else if (checkTaskSession() && taskResults.contains(card)) {
        feedback.textContent = "暂时无法读取输出，请重试。";
        button.disabled = false;
      }
    }
  });
}

async function readTasks() {
  try {
    const pending = pendingRequests();
    const query = detailId
      ? (pending[detailId] ? `request_id=${pending[detailId]}` : "")
      : Object.entries(pending).map(([task, id]) => `pending=${task}.${id}`).join("&");
    const snapshot = await request(query ? `${taskPath}?${query}` : taskPath, { headers: sessionHeaders });
    return {
      version: snapshot.snapshot_version, tasks: readTaskRows(snapshot),
      outputId: detailId ? snapshot.output_id : null,
    };
  } catch (error) {
    if (detailId && error.status === 404 && isDecimal(error.snapshotVersion)) {
      return { version: error.snapshotVersion, tasks: null };
    }
    throw error;
  }
}

function showReadFailure(error) {
  markLastConfirmed(error instanceof VersionCoordinationError
    ? error.message : "暂时无法读取任务，请刷新此页。");
}

async function refreshTasks() {
  if (!checkTaskSession() || pageSuspended) return;
  const epoch = readEpoch;
  const requestNumber = ++lastRequest;
  if (displayedVersion === null) taskFeedback.textContent = "正在读取任务。";
  try {
    const { version, tasks, outputId } = await readTasks();
    if (sessionCheck) await sessionCheck;
    await withVersionFloor((stored) => {
      if (epoch !== readEpoch) return;
      if (earlierVersion(version, versionFloor)) {
        if ((taskResults.hidden || displayedVersion === null) && requestNumber === lastRequest) {
          markLastConfirmed("尚未取得当前任务，请刷新此页。");
        }
        return;
      }
      if (version === displayedVersion && requestNumber < reportedRequest) return;
      if (stored !== version) accessVersionStorage(() => localStorage.setItem(versionKey, version));
      versionFloor = version;
      const pending = pendingRequests();
      if (tasks?.some((task) => task.cancellation?.request_id !== pending[task.task_id])) {
        markLastConfirmed("取消请求已变化，请刷新核对。");
        return;
      }
      const signature = JSON.stringify(tasks?.map((task) => task.cancellation?.request_id));
      const resolved = tasks?.filter((task) => ["completed", "failed", "cancelled"].includes(task.status)
        && ["cancelled", "sealed", "ineligible"].includes(task.cancellation?.state)) ?? [];
      if (resolved.length) {
        for (const task of resolved) delete pending[task.task_id];
        accessVersionStorage(() => localStorage.setItem(pendingKey, JSON.stringify(pending)));
      }
      // 已显示的同版本只更新反馈。历史恢复重新构建卡片，丢弃旧输出和读取状态。
      if (taskResults.hidden || version !== displayedVersion || signature !== displayedPending
          || cancelControls.some(control => control.disabled || control.hidden)) {
        const focused = document.activeElement;
        const focusedId = detailId && document.hasFocus() && taskResults.contains(focused) && focused.id;
        cancelControls = [];
        const cards = document.createDocumentFragment();
        for (const task of tasks ?? []) cards.append(taskCard(task, outputId));
        taskResults.replaceChildren(cards);
        taskResults.hidden = false;
        if (focusedId) {
          const target = byId(focusedId) ?? byId("detail-task-status");
          target?.focus();
        }
        displayedPending = signature;
      }
      displayedVersion = version;
      reportedRequest = Math.max(requestNumber, reportedRequest);
      if (tasks === null) taskFeedback.textContent = "未找到该任务。";
      else taskFeedback.textContent = tasks.length ? "已更新任务。" : "暂无本人任务。";
    });
  } catch (error) {
    if (error.status === 401 || error.status === 403) {
      invalidateTaskSession();
    } else if (epoch === readEpoch && requestNumber === lastRequest && checkTaskSession()) {
      reportedRequest = requestNumber;
      showReadFailure(error);
    }
  }
}

async function recheckVersionFloor() {
  try {
    await withVersionFloor();
  } catch (error) {
    if (checkTaskSession() && !taskResults.hidden) showReadFailure(error);
  }
}

refreshButton.addEventListener("click", refreshTasks);
window.addEventListener("storage", (event) => {
  if (!checkTaskSession()) return;
  if (event.key === versionKey || event.key === null) return recheckVersionFloor();
  if (event.key === pendingKey) {
    markLastConfirmed("取消请求已变化，正在核对。");
    return refreshTasks();
  }
});
function checkVisibleSession() {
  if (document.visibilityState !== "visible" || pageSuspended || !checkTaskSession()) return;
  sessionCheck ??= request("/api/session", { headers: sessionHeaders })
    .catch((error) => {
      if (error.status === 401 || error.status === 403) invalidateTaskSession();
    })
    .finally(() => { sessionCheck = null; });
  return sessionCheck;
}

document.addEventListener("visibilitychange", checkVisibleSession);
// 退出响应丢失时，按服务端的会话状态清屏。
window.setInterval(checkVisibleSession, 2000);
window.addEventListener("pagehide", (event) => {
  if (!event.persisted) return;
  pageSuspended = true;
  readEpoch += 1;
  taskResults.hidden = true;
  if (displayedVersion !== null) markLastConfirmed("返回时重新核对任务。");
});
window.addEventListener("pageshow", async (event) => {
  if (!event.persisted || !checkTaskSession()) return;
  pageSuspended = false;
  if (displayedVersion !== null) markLastConfirmed("正在重新核对任务。");
  await recheckVersionFloor();
  await refreshTasks();
});
refreshTasks();
