"use client";

import { usePathname } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

export type TaskImportance = "high" | "medium" | "low";
export type TaskKind = "academic" | "administrative" | "optional";
export type TaskQuadrant = "do-first" | "schedule" | "delegate" | "eliminate";
export type TaskRecurrence = "none" | "weekly";

export type StudyTask = {
  id: string;
  title: string;
  dueDate: string;
  course: string;
  completed: boolean;
  importance: TaskImportance;
  kind: TaskKind;
  quadrant: TaskQuadrant;
  quadrantOverride: TaskQuadrant | null;
  estimatedHours: number;
  estimatedPomodoros: number;
  completedPomodoros: number;
  dependsOn: string[];
  recurrence: TaskRecurrence;
  lastPomodoroSessionId: string | null;
  updatedAt: string;
};

export type NewStudyTask = Pick<StudyTask, "title" | "dueDate" | "course"> &
  Partial<
    Pick<
      StudyTask,
      | "importance"
      | "kind"
      | "estimatedHours"
      | "estimatedPomodoros"
      | "dependsOn"
      | "recurrence"
    >
  >;

export type StudyTaskImportResult = {
  added: number;
  skipped: number;
};

type TasksContextValue = {
  userId: number | null;
  tasks: StudyTask[];
  loaded: boolean;
  syncError: string;
  autoPrioritizationEnabled: boolean;
  setAutoPrioritizationEnabled: (enabled: boolean) => void;
  addTask: (task: NewStudyTask) => void;
  addGeneratedTasks: (
    tasks: NewStudyTask[],
    expectedUserId: number,
  ) => Promise<StudyTaskImportResult>;
  updateTask: (
    id: string,
    changes: Partial<
      Pick<
        StudyTask,
        | "title"
        | "dueDate"
        | "course"
        | "importance"
        | "kind"
        | "estimatedHours"
        | "estimatedPomodoros"
        | "dependsOn"
        | "recurrence"
      >
    >,
  ) => void;
  toggleTask: (id: string) => void;
  deleteTask: (id: string) => void;
  moveTask: (id: string, quadrant: TaskQuadrant) => void;
  returnToAutomatic: (id: string) => void;
  recordPomodoroSession: (taskId: string, sessionId: string) => void;
};

const STORAGE_KEY = "studysync-study-tasks";
const AUTO_PRIORITY_KEY = "studysync-auto-prioritization";
const SYNCED_TASKS_KEY = "studysync-synced-study-tasks";
const NOTIFICATION_KEY = "studysync-study-task-notifications";
const TasksContext = createContext<TasksContextValue | null>(null);

const quadrants: TaskQuadrant[] = [
  "do-first",
  "schedule",
  "delegate",
  "eliminate",
];

function isTaskQuadrant(value: unknown): value is TaskQuadrant {
  return (
    typeof value === "string" &&
    quadrants.some((quadrant) => quadrant === value)
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function createTaskId() {
  if (
    typeof globalThis.crypto !== "undefined" &&
    typeof globalThis.crypto.randomUUID === "function"
  ) {
    return globalThis.crypto.randomUUID();
  }

  if (
    typeof globalThis.crypto !== "undefined" &&
    typeof globalThis.crypto.getRandomValues === "function"
  ) {
    const values = new Uint32Array(2);
    globalThis.crypto.getRandomValues(values);
    return `${values[0].toString(16)}-${values[1].toString(16)}`;
  }

  return `${Date.now().toString(16)}-${Math.random().toString(16).slice(2)}`;
}

export function getLocalDateKey(date = new Date()) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function getTaskDaysRemaining(
  dueDate: string,
  today = getLocalDateKey(),
) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dueDate)) return null;

  const due = new Date(`${dueDate}T00:00:00`);
  const todayDate = new Date(`${today}T00:00:00`);

  if (Number.isNaN(due.getTime()) || Number.isNaN(todayDate.getTime())) {
    return null;
  }

  if (
    getLocalDateKey(due) !== dueDate ||
    getLocalDateKey(todayDate) !== today
  ) {
    return null;
  }

  const dueDay = Date.UTC(due.getFullYear(), due.getMonth(), due.getDate());
  const currentDay = Date.UTC(
    todayDate.getFullYear(),
    todayDate.getMonth(),
    todayDate.getDate(),
  );

  return Math.round((dueDay - currentDay) / 86_400_000);
}

export function getAutomaticQuadrant(
  task: Pick<StudyTask, "dueDate" | "importance">,
  today = getLocalDateKey(),
): TaskQuadrant {
  const daysRemaining = getTaskDaysRemaining(task.dueDate, today);

  if (daysRemaining !== null && daysRemaining < 0) return "do-first";

  if (daysRemaining !== null && daysRemaining <= 3) {
    return task.importance === "low" ? "delegate" : "do-first";
  }

  return task.importance === "low" ? "eliminate" : "schedule";
}

function normalizeTask(value: unknown): StudyTask | null {
  if (
    !isRecord(value) ||
    typeof value.id !== "string" ||
    typeof value.title !== "string"
  ) {
    return null;
  }

  const importance: TaskImportance =
    value.importance === "high" || value.importance === "low"
      ? value.importance
      : "medium";

  const kind: TaskKind =
    value.kind === "administrative" || value.kind === "optional"
      ? value.kind
      : "academic";

  const savedQuadrant = isTaskQuadrant(value.quadrant) ? value.quadrant : null;
  const savedOverride = isTaskQuadrant(value.quadrantOverride)
    ? value.quadrantOverride
    : null;

  const quadrant = savedQuadrant
    ? savedQuadrant
    : getAutomaticQuadrant({
        dueDate: typeof value.dueDate === "string" ? value.dueDate : "",
        importance,
      });

  return {
    id: value.id,
    title: value.title,
    dueDate: typeof value.dueDate === "string" ? value.dueDate : "",
    course: typeof value.course === "string" ? value.course : "",
    completed: value.completed === true,
    importance,
    kind,
    quadrant,
    quadrantOverride: savedOverride,
    estimatedHours:
      typeof value.estimatedHours === "number" &&
      Number.isFinite(value.estimatedHours) &&
      value.estimatedHours >= 0
        ? value.estimatedHours
        : 1,
    estimatedPomodoros:
      typeof value.estimatedPomodoros === "number" &&
      Number.isFinite(value.estimatedPomodoros) &&
      value.estimatedPomodoros >= 0
        ? Math.floor(value.estimatedPomodoros)
        : 1,
    completedPomodoros:
      typeof value.completedPomodoros === "number" &&
      Number.isFinite(value.completedPomodoros) &&
      value.completedPomodoros >= 0
        ? Math.floor(value.completedPomodoros)
        : 0,
    dependsOn: Array.isArray(value.dependsOn)
      ? value.dependsOn.filter((id): id is string => typeof id === "string")
      : [],
    recurrence: value.recurrence === "weekly" ? "weekly" : "none",
    lastPomodoroSessionId:
      typeof value.lastPomodoroSessionId === "string"
        ? value.lastPomodoroSessionId
        : null,
    updatedAt:
      typeof value.updatedAt === "string" &&
      !Number.isNaN(Date.parse(value.updatedAt))
        ? value.updatedAt
        : new Date(0).toISOString(),
  };
}

function withAutomaticQuadrant(task: StudyTask, today: string): StudyTask {
  const quadrant = task.quadrantOverride ?? getAutomaticQuadrant(task, today);

  if (quadrant === task.quadrant) return task;

  return { ...task, quadrant, updatedAt: new Date().toISOString() };
}

function nextWeekDate(dueDate: string) {
  const next = dueDate
    ? new Date(`${dueDate}T00:00:00`)
    : new Date(`${getLocalDateKey()}T00:00:00`);

  next.setDate(next.getDate() + 7);

  return getLocalDateKey(next);
}

function createStudyTask(
  input: NewStudyTask,
  automaticPrioritization: boolean,
  today: string,
): StudyTask {
  const task: StudyTask = {
    id: createTaskId(),
    title: input.title.trim(),
    dueDate: input.dueDate,
    course: input.course.trim(),
    completed: false,
    importance: input.importance ?? "medium",
    kind: input.kind ?? "academic",
    quadrant: "schedule",
    quadrantOverride: null,
    estimatedHours: input.estimatedHours ?? 1,
    estimatedPomodoros: input.estimatedPomodoros ?? 1,
    completedPomodoros: 0,
    dependsOn: input.dependsOn ?? [],
    recurrence: input.recurrence ?? "none",
    lastPomodoroSessionId: null,
    updatedAt: new Date().toISOString(),
  };

  return automaticPrioritization ? withAutomaticQuadrant(task, today) : task;
}

function getTaskMatchKey(
  task: Pick<StudyTask, "title" | "course" | "dueDate">,
) {
  return JSON.stringify([
    task.title.trim().toLowerCase(),
    task.course.trim().toLowerCase(),
    task.dueDate,
  ]);
}

function validateGeneratedTask(task: NewStudyTask) {
  const title = task.title.trim();
  const course = task.course.trim();

  if (!title || title.length > 200 || course.length > 200) {
    throw new Error("A generated task contains an invalid title or course.");
  }

  if (getTaskDaysRemaining(task.dueDate) === null) {
    throw new Error("A generated task contains an invalid study date.");
  }

  if (
    task.estimatedHours !== undefined &&
    (!Number.isFinite(task.estimatedHours) ||
      task.estimatedHours < 0 ||
      task.estimatedHours > 500)
  ) {
    throw new Error("A generated task contains an invalid study duration.");
  }

  if (
    task.estimatedPomodoros !== undefined &&
    (!Number.isInteger(task.estimatedPomodoros) ||
      task.estimatedPomodoros < 0 ||
      task.estimatedPomodoros > 1000)
  ) {
    throw new Error("A generated task contains an invalid Pomodoro estimate.");
  }
}

async function responseError(response: Response, operation: string) {
  let detail = "";

  try {
    const body: unknown = await response.json();

    if (isRecord(body) && typeof body.detail === "string") {
      detail = body.detail;
    }
  } catch {
    detail = "";
  }

  if (response.status === 401) {
    return `Sign in to sync planner tasks. ${detail}`.trim();
  }

  return detail || `${operation} failed with status ${response.status}.`;
}

async function getAuthenticatedUserId(
  signal?: AbortSignal,
): Promise<number | null> {
  const response = await fetch("/api/auth/me", {
    cache: "no-store",
    signal,
  });

  if (response.status === 401) return null;

  if (!response.ok) {
    throw new Error(await responseError(response, "Verifying your session"));
  }

  const data: unknown = await response.json();

  if (
    !isRecord(data) ||
    typeof data.user_id !== "number" ||
    !Number.isSafeInteger(data.user_id) ||
    data.user_id <= 0
  ) {
    throw new Error("The authentication service returned an invalid user ID.");
  }

  return data.user_id;
}

async function readRemoteTasks() {
  const response = await fetch("/api/study-tasks", { cache: "no-store" });

  if (!response.ok) {
    throw new Error(await responseError(response, "Loading planner tasks"));
  }

  const data: unknown = await response.json();

  if (
    !isRecord(data) ||
    !Array.isArray(data.tasks) ||
    typeof data.autoPrioritizationEnabled !== "boolean"
  ) {
    throw new Error("The study tasks service returned invalid planner data.");
  }

  return {
    tasks: data.tasks
      .map(normalizeTask)
      .filter((task): task is StudyTask => task !== null),
    autoPrioritizationEnabled: data.autoPrioritizationEnabled,
  };
}

export function StudyTasksProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [userId, setUserId] = useState<number | null | undefined>(undefined);

  useEffect(() => {
    let controller: AbortController | undefined;

    function refreshSession() {
      controller?.abort();

      const requestController = new AbortController();
      controller = requestController;

      void getAuthenticatedUserId(requestController.signal)
        .then((authenticatedUserId) => {
          if (!requestController.signal.aborted) {
            setUserId(authenticatedUserId);
          }
        })
        .catch(() => {
          if (!requestController.signal.aborted) {
            setUserId(null);
          }
        });
    }

    function handleStorage(event: StorageEvent) {
      if (
        event.key === "auth_session" ||
        event.key === "user_id" ||
        event.key === null
      ) {
        setUserId(undefined);
        refreshSession();
      }
    }

    refreshSession();

    window.addEventListener("focus", refreshSession);
    window.addEventListener("storage", handleStorage);

    return () => {
      controller?.abort();
      window.removeEventListener("focus", refreshSession);
      window.removeEventListener("storage", handleStorage);
    };
  }, [pathname]);

  return (
    <AccountStudyTasksProvider
      key={userId === undefined ? "checking" : (userId ?? "guest")}
      userId={userId}
    >
      {children}
    </AccountStudyTasksProvider>
  );
}

function AccountStudyTasksProvider({
  children,
  userId,
}: {
  children: ReactNode;
  userId: number | null | undefined;
}) {
  const [tasks, setTasks] = useState<StudyTask[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [syncError, setSyncError] = useState("");
  const [autoPrioritizationEnabled, setAutoPrioritizationEnabledState] =
    useState(true);
  const [today, setToday] = useState(getLocalDateKey);

  const active = useRef(true);
  const backendReady = useRef(false);
  const syncedTasks = useRef(new Map<string, string>());
  const syncedAutomatic = useRef<boolean | null>(null);
  const syncQueue = useRef<Promise<void>>(Promise.resolve());
  const notificationsInFlight = useRef(new Set<string>());

  const accountKey = userId ?? "guest";
  const storageKey = `${STORAGE_KEY}_${accountKey}`;
  const autoPriorityKey = `${AUTO_PRIORITY_KEY}_${accountKey}`;
  const syncedTasksKey = `${SYNCED_TASKS_KEY}_${accountKey}`;
  const notificationKey = `${NOTIFICATION_KEY}_${accountKey}`;

  useEffect(() => {
    active.current = true;

    return () => {
      active.current = false;
    };
  }, []);

  const verifyAccount = useCallback(async () => {
    if (!active.current || userId == null) {
      throw new Error("Sign in to sync planner tasks.");
    }

    const authenticatedUserId = await getAuthenticatedUserId();

    if (!active.current || authenticatedUserId !== userId) {
      throw new Error("Your session has changed. Please reload the planner.");
    }
  }, [userId]);

  const persistSyncedTasks = useCallback(() => {
    if (!active.current || userId == null) return;

    try {
      window.localStorage.setItem(
        syncedTasksKey,
        JSON.stringify([...syncedTasks.current.entries()]),
      );
    } catch (error) {
      console.error("Unable to save planner synchronization metadata.", error);
    }
  }, [syncedTasksKey, userId]);

  const saveTask = useCallback(
    async (task: StudyTask) => {
      await verifyAccount();

      const response = await fetch(
        `/api/study-tasks/${encodeURIComponent(task.id)}`,
        {
          method: "PUT",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(task),
        },
      );

      if (!response.ok) {
        throw new Error(await responseError(response, "Saving planner tasks"));
      }

      if (!active.current) {
        throw new Error("Your planner session has changed.");
      }

      syncedTasks.current.set(task.id, JSON.stringify(task));
      persistSyncedTasks();
    },
    [verifyAccount, persistSyncedTasks],
  );

  useEffect(() => {
    if (userId === undefined) return;

    let cancelled = false;

    async function loadTasks() {
      let cachedTasks: StudyTask[] = [];
      let cachedAutomatic = true;
      let cachedSyncedTasks = new Map<string, string>();

      try {
        const saved: unknown = JSON.parse(
          window.localStorage.getItem(storageKey) ?? "[]",
        );

        if (Array.isArray(saved)) {
          cachedTasks = saved
            .map(normalizeTask)
            .filter((task): task is StudyTask => task !== null);
        }

        cachedAutomatic =
          window.localStorage.getItem(autoPriorityKey) !== "false";

        const savedSyncMetadata: unknown = JSON.parse(
          window.localStorage.getItem(syncedTasksKey) ?? "[]",
        );

        if (Array.isArray(savedSyncMetadata)) {
          cachedSyncedTasks = new Map(
            savedSyncMetadata.filter(
              (entry): entry is [string, string] =>
                Array.isArray(entry) &&
                entry.length === 2 &&
                typeof entry[0] === "string" &&
                typeof entry[1] === "string",
            ),
          );
        }
      } catch (error) {
        console.error("Unable to load the local StudySync task cache.", error);
      }

      if (cancelled) return;

      syncedTasks.current = cachedSyncedTasks;

      if (userId === null) {
        backendReady.current = false;
        setTasks(cachedTasks);
        setAutoPrioritizationEnabledState(cachedAutomatic);
        setSyncError("Sign in to sync planner tasks.");
        setLoaded(true);
        return;
      }

      try {
        await verifyAccount();

        let data = await readRemoteTasks();

        await verifyAccount();

        if (cancelled) return;

        const remoteById = new Map(data.tasks.map((task) => [task.id, task]));

        const localUpserts = cachedTasks.filter((task) => {
          const remoteTask = remoteById.get(task.id);
          const cachedSnapshot = cachedSyncedTasks.get(task.id);

          if (cachedSnapshot === JSON.stringify(task)) return false;

          return (
            !remoteTask ||
            Date.parse(task.updatedAt) > Date.parse(remoteTask.updatedAt)
          );
        });

        for (const task of localUpserts) {
          if (cancelled) return;
          if (remoteById.has(task.id)) continue;

          await verifyAccount();

          const response = await fetch("/api/study-tasks", {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ ...task, dependsOn: [] }),
          });

          if (!response.ok) {
            throw new Error(
              await responseError(response, "Migrating planner tasks"),
            );
          }
        }

        for (const task of localUpserts) {
          if (cancelled) return;
          if (!remoteById.has(task.id) && task.dependsOn.length === 0) {
            continue;
          }

          await verifyAccount();

          const response = await fetch(
            `/api/study-tasks/${encodeURIComponent(task.id)}`,
            {
              method: "PUT",
              headers: { "content-type": "application/json" },
              body: JSON.stringify(task),
            },
          );

          if (!response.ok) {
            throw new Error(
              await responseError(response, "Migrating planner tasks"),
            );
          }
        }

        if (localUpserts.length > 0) {
          await verifyAccount();
          data = await readRemoteTasks();
        }

        await verifyAccount();

        if (cancelled) return;

        backendReady.current = true;

        syncedTasks.current = new Map(
          data.tasks.map((task) => [task.id, JSON.stringify(task)]),
        );

        syncedAutomatic.current = data.autoPrioritizationEnabled;

        persistSyncedTasks();
        setTasks(data.tasks);
        setAutoPrioritizationEnabledState(data.autoPrioritizationEnabled);
        setSyncError("");
      } catch (error) {
        if (cancelled) return;

        backendReady.current = false;
        setTasks(cachedTasks);
        setAutoPrioritizationEnabledState(cachedAutomatic);

        setSyncError(
          error instanceof Error
            ? `${error.message} Your changes are currently saved only on this device.`
            : "Planner tasks could not be synced. Your changes are currently saved only on this device.",
        );
      } finally {
        if (!cancelled) setLoaded(true);
      }
    }

    const timer = window.setTimeout(() => void loadTasks(), 0);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [
    userId,
    storageKey,
    autoPriorityKey,
    syncedTasksKey,
    verifyAccount,
    persistSyncedTasks,
  ]);

  useEffect(() => {
    if (!loaded || userId === undefined) return;

    try {
      window.localStorage.setItem(storageKey, JSON.stringify(tasks));
      window.localStorage.setItem(
        autoPriorityKey,
        String(autoPrioritizationEnabled),
      );
    } catch (error) {
      console.error("Unable to save StudySync study tasks.", error);
    }
  }, [
    tasks,
    loaded,
    userId,
    storageKey,
    autoPriorityKey,
    autoPrioritizationEnabled,
  ]);

  useEffect(() => {
    if (!loaded || !backendReady.current) return;

    const changedTasks = tasks.filter(
      (task) => syncedTasks.current.get(task.id) !== JSON.stringify(task),
    );

    if (changedTasks.length === 0) return;

    syncQueue.current = syncQueue.current
      .then(async () => {
        for (const task of changedTasks) {
          if (!active.current) return;

          if (syncedTasks.current.get(task.id) === JSON.stringify(task)) {
            continue;
          }

          await saveTask(task);
        }

        if (active.current) setSyncError("");
      })
      .catch((error: unknown) => {
        if (!active.current) return;

        setSyncError(
          error instanceof Error
            ? `${error.message} Your changes are still saved on this device.`
            : "Planner tasks could not be synced. Your changes are still saved on this device.",
        );
      });
  }, [tasks, loaded, saveTask]);

  useEffect(() => {
    if (!loaded || userId == null || !backendReady.current) return;

    let sentIds = new Set<string>();

    try {
      const saved: unknown = JSON.parse(
        window.localStorage.getItem(notificationKey) ?? "[]",
      );

      if (Array.isArray(saved)) {
        sentIds = new Set(
          saved.filter((id): id is string => typeof id === "string"),
        );
      }
    } catch {
      sentIds = new Set();
    }

    const dueTasks = tasks.filter(
      (task) => !task.completed && task.dueDate === today,
    );

    dueTasks.forEach((task) => {
      if (sentIds.has(task.id) || notificationsInFlight.current.has(task.id)) {
        return;
      }

      notificationsInFlight.current.add(task.id);

      void verifyAccount()
        .then(async () => {
          const response = await fetch("/api/notifications", {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({
              type: "study_task",
              title: "Study task due today",
              message: `${task.title}${task.course ? ` for ${task.course}` : ""} is due today.`,
              link: "/dashboard",
            }),
          });

          if (!response.ok || !active.current) return;

          const existing: unknown = JSON.parse(
            window.localStorage.getItem(notificationKey) ?? "[]",
          );

          const ids = new Set(
            Array.isArray(existing)
              ? existing.filter((id): id is string => typeof id === "string")
              : [],
          );

          ids.add(task.id);

          window.localStorage.setItem(
            notificationKey,
            JSON.stringify([...ids]),
          );
        })
        .catch(() => {})
        .finally(() => {
          notificationsInFlight.current.delete(task.id);
        });
    });
  }, [tasks, loaded, today, userId, notificationKey, verifyAccount]);

  useEffect(() => {
    if (!loaded || !backendReady.current) return;
    if (syncedAutomatic.current === autoPrioritizationEnabled) return;

    syncQueue.current = syncQueue.current
      .then(async () => {
        if (!active.current) return;

        if (syncedAutomatic.current === autoPrioritizationEnabled) return;

        await verifyAccount();

        const response = await fetch("/api/study-tasks/settings", {
          method: "PUT",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({
            autoPrioritizationEnabled,
          }),
        });

        if (!response.ok) {
          throw new Error(
            await responseError(response, "Saving planner settings"),
          );
        }

        syncedAutomatic.current = autoPrioritizationEnabled;
      })
      .catch((error: unknown) => {
        if (!active.current) return;

        setSyncError(
          error instanceof Error
            ? `${error.message} Your changes are still saved on this device.`
            : "Planner settings could not be synced. Your changes are still saved on this device.",
        );
      });
  }, [loaded, autoPrioritizationEnabled, verifyAccount]);

  useEffect(() => {
    const refreshDate = () => setToday(getLocalDateKey());
    const interval = window.setInterval(refreshDate, 60_000);

    document.addEventListener("visibilitychange", refreshDate);

    return () => {
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", refreshDate);
    };
  }, []);

  useEffect(() => {
    if (!loaded || !autoPrioritizationEnabled) return;

    const timeout = window.setTimeout(() => {
      setTasks((current) => {
        let changed = false;

        const next = current.map((task) => {
          const evaluated = withAutomaticQuadrant(task, today);

          if (evaluated.quadrant !== task.quadrant) changed = true;

          return evaluated;
        });

        return changed ? next : current;
      });
    }, 0);

    return () => window.clearTimeout(timeout);
  }, [today, loaded, autoPrioritizationEnabled]);

  function setAutoPrioritizationEnabled(enabled: boolean) {
    setAutoPrioritizationEnabledState(enabled);

    if (enabled) {
      setTasks((current) =>
        current.map((task) => withAutomaticQuadrant(task, today)),
      );
    }
  }

  function addTask(input: NewStudyTask) {
    const task = createStudyTask(input, autoPrioritizationEnabled, today);
    setTasks((current) => [...current, task]);
  }

  async function addGeneratedTasks(
    inputs: NewStudyTask[],
    expectedUserId: number,
  ): Promise<StudyTaskImportResult> {
    if (
      !loaded ||
      !backendReady.current ||
      userId == null ||
      userId !== expectedUserId
    ) {
      throw new Error(
        "Your planner is not connected to the authenticated account. Please reload and try again.",
      );
    }

    inputs.forEach(validateGeneratedTask);

    const candidates = inputs.map((input) =>
      createStudyTask(input, autoPrioritizationEnabled, today),
    );

    const job = syncQueue.current.then(async () => {
      await verifyAccount();

      const remote = await readRemoteTasks();

      await verifyAccount();

      const existingKeys = new Set(
        [...remote.tasks, ...tasks].map(getTaskMatchKey),
      );

      let added = 0;
      let skipped = 0;

      try {
        for (const task of candidates) {
          const matchKey = getTaskMatchKey(task);

          if (existingKeys.has(matchKey)) {
            skipped += 1;
            continue;
          }

          await saveTask(task);

          existingKeys.add(matchKey);
          added += 1;

          setTasks((current) =>
            current.some((existing) => existing.id === task.id)
              ? current
              : [...current, task],
          );
        }
      } catch (error) {
        const message =
          error instanceof Error
            ? error.message
            : "Unable to import study tasks.";

        throw new Error(
          `${added} task(s) saved before the import stopped. ${message}`,
        );
      }

      return { added, skipped };
    });

    syncQueue.current = job.then(
      () => undefined,
      () => undefined,
    );

    return job;
  }

  function updateTask(
    id: string,
    changes: Parameters<TasksContextValue["updateTask"]>[1],
  ) {
    setTasks((current) =>
      current.map((task) => {
        if (task.id !== id) return task;

        const updated = {
          ...task,
          ...changes,
          updatedAt: new Date().toISOString(),
        };

        return autoPrioritizationEnabled
          ? withAutomaticQuadrant(updated, today)
          : updated;
      }),
    );
  }

  function toggleTask(id: string) {
    setTasks((current) => {
      const next: StudyTask[] = [];

      for (const task of current) {
        if (task.id !== id) {
          next.push(task);
          continue;
        }

        const completedTask = {
          ...task,
          completed: !task.completed,
          updatedAt: new Date().toISOString(),
        };

        next.push(completedTask);

        if (!completedTask.completed || task.recurrence !== "weekly") {
          continue;
        }

        const recurringTask: StudyTask = {
          ...task,
          id: createTaskId(),
          dueDate: nextWeekDate(task.dueDate),
          completed: false,
          quadrantOverride: null,
          completedPomodoros: 0,
          lastPomodoroSessionId: null,
          updatedAt: new Date().toISOString(),
        };

        next.push(
          autoPrioritizationEnabled
            ? withAutomaticQuadrant(recurringTask, today)
            : recurringTask,
        );
      }

      return next;
    });
  }

  function deleteTask(id: string) {
    if (backendReady.current) {
      syncQueue.current = syncQueue.current
        .then(async () => {
          await verifyAccount();

          const response = await fetch(
            `/api/study-tasks/${encodeURIComponent(id)}`,
            { method: "DELETE" },
          );

          if (!response.ok && response.status !== 404) {
            throw new Error(
              await responseError(response, "Deleting planner task"),
            );
          }

          syncedTasks.current.delete(id);
          persistSyncedTasks();
        })
        .catch((error: unknown) => {
          if (!active.current) return;

          console.error("Unable to sync planner task deletion.", error);

          setSyncError(
            "The task was removed from this device, but its deletion could not be synced. It may reappear after reconnecting.",
          );
        });
    }

    setTasks((current) =>
      current
        .filter((task) => task.id !== id)
        .map((task) => ({
          ...task,
          dependsOn: task.dependsOn.filter((dependency) => dependency !== id),
          updatedAt: task.dependsOn.includes(id)
            ? new Date().toISOString()
            : task.updatedAt,
        })),
    );
  }

  function moveTask(id: string, quadrant: TaskQuadrant) {
    setTasks((current) =>
      current.map((task) =>
        task.id === id
          ? {
              ...task,
              quadrant,
              quadrantOverride: quadrant,
              updatedAt: new Date().toISOString(),
            }
          : task,
      ),
    );
  }

  function returnToAutomatic(id: string) {
    setTasks((current) =>
      current.map((task) =>
        task.id === id
          ? {
              ...task,
              quadrantOverride: null,
              quadrant: autoPrioritizationEnabled
                ? getAutomaticQuadrant(task, today)
                : task.quadrant,
              updatedAt: new Date().toISOString(),
            }
          : task,
      ),
    );
  }

  function recordPomodoroSession(taskId: string, sessionId: string) {
    setTasks((current) =>
      current.map((task) =>
        task.id === taskId && task.lastPomodoroSessionId !== sessionId
          ? {
              ...task,
              completedPomodoros: task.completedPomodoros + 1,
              lastPomodoroSessionId: sessionId,
              updatedAt: new Date().toISOString(),
            }
          : task,
      ),
    );
  }

  return (
    <TasksContext.Provider
      value={{
        userId: userId ?? null,
        tasks,
        loaded,
        syncError,
        autoPrioritizationEnabled,
        setAutoPrioritizationEnabled,
        addTask,
        addGeneratedTasks,
        updateTask,
        toggleTask,
        deleteTask,
        moveTask,
        returnToAutomatic,
        recordPomodoroSession,
      }}
    >
      {children}
    </TasksContext.Provider>
  );
}

export function useStudyTasks() {
  const context = useContext(TasksContext);

  if (!context) {
    throw new Error("useStudyTasks must be used inside StudyTasksProvider");
  }

  return context;
}
