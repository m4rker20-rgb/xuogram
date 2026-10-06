# Windows containment research — Job Objects / AppContainer / MIC / CPython
Primary sources only (learn.microsoft.com, github.com/python/cpython). Compiled ~early 2027.
Consumer: C++/Qt6/MSVC 2022 x64 desktop app that must run UNTRUSTED user-written Python plugins.

---

## TOPIC A — WINDOWS JOB OBJECTS

### A.0 URL corrections (several requested URLs are 404)

| Requested URL | Result | Correct URL |
|---|---|---|
| `/win32/api/jobapi2/nf-jobapi2-createjobobject` | 404 | `https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-createjobobjecta` |
| `/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject` | 404 | `https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject` (**note the real typo in the slug: "processt", one `s` after "proce"** — it is `nf-jobapi2-assignprocesstojobobject`) |
| `/win32/api/jobapi2/nf-jobapi2-isprocessinjob` | 404 | `https://learn.microsoft.com/en-us/windows/win32/api/jobapi/nf-jobapi-isprocessinjob` (**`jobapi.h`, not `jobapi2.h`**) |
| `/win32/api/winnt/ne-winnt-jobobjectinfoclass` | 404 | enum is documented inside the two function pages only |
| `nf-winbase-createjobobjectw` | 404 | only the `A` variant has its own page; `W` is covered by the `A` page |

Landing page: `https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects` (upd. 2025-07-14)

### A.1 Exact C signatures

**`CreateJobObject`** — winbase.h, Kernel32.dll, min client Windows XP
https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-createjobobjecta
```c
HANDLE CreateJobObjectA(
  [in, optional] LPSECURITY_ATTRIBUTES lpJobAttributes,
  [in, optional] LPCSTR               lpName);
```
- "If lpJobAttributes is NULL, the job object gets a default security descriptor and the handle cannot be inherited. The ACLs in the default security descriptor for a job object come from the primary or impersonation token of the creator."
- Name is limited to MAX_PATH; "Name comparison is case-sensitive."
- **"All processes associated with a job must run in the same session. A job is associated with the session of the first process to be assigned to the job."**
- Returned handle has `JOB_OBJECT_ALL_ACCESS`.

**`AssignProcessToJobObject`** — jobapi2.h
https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject
```c
BOOL AssignProcessToJobObject([in] HANDLE hJob, [in] HANDLE hProcess);
```
- `hJob` needs `JOB_OBJECT_ASSIGN_PROCESS`; `hProcess` needs `PROCESS_SET_QUOTA` and `PROCESS_TERMINATE`.

**`SetInformationJobObject`** — jobapi2.h, "Sets limits for a job object."
https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-setinformationjobobject
```c
BOOL SetInformationJobObject(
  [in] HANDLE             hJob,
  [in] JOBOBJECTINFOCLASS JobObjectInformationClass,
  [in] LPVOID             lpJobObjectInformation,
  [in] DWORD              cbJobObjectInformationLength);
```
- `hJob` needs `JOB_OBJECT_SET_ATTRIBUTES`.

**`QueryInformationJobObject`** — jobapi2.h, "Retrieves limit and job state information from the job object."
https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-queryinformationjobobject
```c
BOOL QueryInformationJobObject(
  [in, optional] HANDLE             hJob,
  [in]            JOBOBJECTINFOCLASS JobObjectInformationClass,
  [out]           LPVOID             lpJobObjectInformation,
  [in]            DWORD              cbJobObjectInformationLength,
  [out, optional] LPDWORD            lpReturnLength);
```
- `hJob` needs `JOB_OBJECT_QUERY`. "If this value is NULL and the calling process is associated with a job, the job associated with the calling process is used. If the job is nested, the immediate job of the calling process is used."

**`TerminateJobObject`** — jobapi2.h
https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-terminatejobobject
```c
BOOL TerminateJobObject([in] HANDLE hJob, [in] UINT uExitCode);
```
- "Terminates all processes currently associated with the job. If the job is nested, this function terminates all processes currently associated with the job and all of its child jobs in the hierarchy."
- `hJob` needs `JOB_OBJECT_TERMINATE`; "The handle for each process in the job object must have the PROCESS_TERMINATE access right."
- **"It is not possible for any of the processes associated with the job to postpone or handle the termination. It is as if TerminateProcess were called for each process associated with the job."**

**`IsProcessInJob`** — jobapi.h (NOT jobapi2.h), needs `_WIN32_WINNT` 0x0501
https://learn.microsoft.com/en-us/windows/win32/api/jobapi/nf-jobapi-isprocessinjob
```c
BOOL IsProcessInJob([in] HANDLE ProcessHandle, [in, optional] HANDLE JobHandle, [out] PBOOL Result);
```
- `ProcessHandle` needs `PROCESS_QUERY_INFORMATION` or `PROCESS_QUERY_LIMITED_INFORMATION`.
- `JobHandle` NULL → "tests if the process is running under any job".
- "An application cannot obtain a handle to the job object in which it is running unless it has the name of the job object. However, an application can call the QueryInformationJobObject function with NULL to obtain information about the job object."

### A.2 `JOB_OBJECT_LIMIT_*` flags — exact names, hex values, doc wording

Source: `https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_basic_limit_information` (upd. 2022-08-23)

```c
typedef struct _JOBOBJECT_BASIC_LIMIT_INFORMATION {
  LARGE_INTEGER PerProcessUserTimeLimit;
  LARGE_INTEGER PerJobUserTimeLimit;
  DWORD          LimitFlags;
  SIZE_T         MinimumWorkingSetSize;
  SIZE_T         MaximumWorkingSetSize;
  DWORD          ActiveProcessLimit;
  ULONG_PTR      Affinity;
  DWORD          PriorityClass;
  DWORD          SchedulingClass;
} JOBOBJECT_BASIC_LIMIT_INFORMATION, *PJOBOBJECT_BASIC_LIMIT_INFORMATION;
```

| Constant | Hex | Documented meaning |
|---|---|---|
| `JOB_OBJECT_LIMIT_WORKINGSET` | `0x00000001` | Same min/max working set for all processes; nested → effective value is the smallest in the chain. |
| `JOB_OBJECT_LIMIT_PROCESS_TIME` | `0x00000002` | "Establishes a user-mode execution time limit for each currently active process and for all future processes associated with the job." (drives `PerProcessUserTimeLimit`, 100-nanosecond ticks) |
| `JOB_OBJECT_LIMIT_JOB_TIME` | `0x00000004` | Per-job user-mode execution time limit. Cannot be combined with `JOB_OBJECT_LIMIT_PRESERVE_JOB_TIME`. |
| **`JOB_OBJECT_LIMIT_ACTIVE_PROCESS`** | **`0x00000008`** | "Establishes a maximum number of simultaneously active processes associated with the job. The ActiveProcessLimit member contains additional information." + "If you try to associate a process with a job, and this causes the active process count to exceed this limit, the process is terminated and the association fails." |
| `JOB_OBJECT_LIMIT_AFFINITY` | `0x00000010` | Nested job affinity must be a subset of the parent's effective affinity, else it is ignored. |
| `JOB_OBJECT_LIMIT_PRIORITY_CLASS` | `0x00000020` | Nested effective value is the lowest priority class in the chain. |
| `JOB_OBJECT_LIMIT_PRESERVE_JOB_TIME` | `0x00000040` | — |
| `JOB_OBJECT_LIMIT_SCHEDULING_CLASS` | `0x00000080` | Values 0..9; default 5. |
| **`JOB_OBJECT_LIMIT_PROCESS_MEMORY`** | **`0x00000100`** | "Causes all processes associated with the job to limit their committed memory. When a process attempts to commit memory that would exceed the per-process limit, it fails. If the job object is associated with a completion port, a `JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT` message is sent to the completion port." Nested → most restrictive in the chain. Requires `JOBOBJECT_EXTENDED_LIMIT_INFORMATION`. |
| **`JOB_OBJECT_LIMIT_JOB_MEMORY`** | **`0x00000200`** | "Causes all processes associated with the job to limit the job-wide sum of their committed memory… a `JOB_OBJECT_MSG_JOB_MEMORY_LIMIT` message is sent". Requires `JOBOBJECT_EXTENDED_LIMIT_INFORMATION`. |
| **`JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION`** | **`0x00000400`** | "Forces a call to the SetErrorMode function with the SEM_NOGPFAULTERRORBOX flag for each process associated with the job. If an exception occurs and the system calls the UnhandledExceptionFilter function, the debugger will be given a chance to act. If there is no debugger, the functions returns EXCEPTION_EXECUTE_HANDLER. Normally, this will cause termination of the process with the exception code as the exit status." |
| **`JOB_OBJECT_LIMIT_BREAKAWAY_OK`** | **`0x00000800`** | "If any process associated with the job creates a child process using the `CREATE_BREAKAWAY_FROM_JOB` flag while this limit is in effect, the child process is not associated with the job." |
| **`JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK`** | **`0x00001000`** | "Allows any process associated with the job to create child processes that are not associated with the job." + "If the job is nested and its immediate job object allows breakaway, the child process breaks away from the immediate job object and from each job in the parent job chain, moving up the hierarchy until it reaches a job that does not permit breakaway. If the immediate job object does not allow breakaway, the child process does not break away even if jobs in its parent job chain allow it." |
| **`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`** | **`0x00002000`** | "Causes all processes associated with the job to terminate when the last handle to the job is closed." |
| `JOB_OBJECT_LIMIT_SUBSET_AFFINITY` | `0x00004000` | "must be combined with `JOB_OBJECT_LIMIT_AFFINITY`"; "supported starting with Windows 7 and Windows Server 2008 R2". |

### A.3 `JOBOBJECT_EXTENDED_LIMIT_INFORMATION`

https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information (upd. 2021-04-02)
```c
typedef struct _JOBOBJECT_EXTENDED_LIMIT_INFORMATION {
  JOBOBJECT_BASIC_LIMIT_INFORMATION BasicLimitInformation;
  IO_COUNTERS                       IoInfo;
  SIZE_T                           ProcessMemoryLimit;
  SIZE_T                           JobMemoryLimit;
  SIZE_T                           PeakProcessMemoryUsed;
  SIZE_T                           PeakJobMemoryUsed;
} JOBOBJECT_EXTENDED_LIMIT_INFORMATION, *PJOBOBJECT_EXTENDED_LIMIT_INFORMATION;
```
- `IoInfo` — "Reserved."
- `ProcessMemoryLimit` — honored only with `JOB_OBJECT_LIMIT_PROCESS_MEMORY`; `JobMemoryLimit` — only with `JOB_OBJECT_LIMIT_JOB_MEMORY`.
- "the job memory and process memory limits are very similar in operation, but they are independent. You could set a job-wide limit of 100 MB with a per-process limit of 10 MB."
- `BasicLimitInformation.LimitFlags` is where the `JOB_OBJECT_LIMIT_*` bits go. Set via `SetInformationJobObject(hJob, JobObjectExtendedLimitInformation, ...)` — **`JobObjectExtendedLimitInformation` = 9**.

### A.4 `JOBOBJECTINFOCLASS` values actually documented

`SetInformationJobObject` page (upd. 2021-11-23) lists exactly 13 settable classes:
`JobObjectAssociateCompletionPortInformation`=7, `JobObjectBasicLimitInformation`=2, `JobObjectBasicUIRestrictions`=4, `JobObjectCpuRateControlInformation`=15, `JobObjectEndOfJobTimeInformation`=6, **`JobObjectExtendedLimitInformation`=9**, `JobObjectGroupInformation`=11, `JobObjectGroupInformationEx`=14, `JobObjectLimitViolationInformation2`=34, `JobObjectNetRateControlInformation`=32, `JobObjectNotificationLimitInformation`=12, `JobObjectNotificationLimitInformation2`=33, `JobObjectSecurityLimitInformation`=5.

`JobObjectSecurityLimitInformation` doc text: **"This flag is not supported. Applications must set security limitations individually for each process."**

`QueryInformationJobObject` page (upd. 2021-10-13) lists 16, adding `JobObjectBasicAccountingInformation`=1, `JobObjectBasicAndIoAccountingInformation`=8, `JobObjectBasicProcessIdList`=3, `JobObjectLimitViolationInformation`=13.

**GAP:** ordinal **10 is absent from both tables**. The name that belongs there (`JobObjectNestedLimitInformation`) is **not documented anywhere on learn.microsoft.com** — Microsoft Learn's own search API for the exact term returns `count: 0`. **Treat `JobObjectNestedLimitInformation` as non-public/undocumented** (see B.5).

Containment-relevant: **`JobObjectBasicProcessIdList` (3)** returns `JOBOBJECT_BASIC_PROCESS_ID_LIST`, which enumerates the PIDs in the job.

### A.5 NESTED JOB OBJECTS — exact version statements

Source: `https://learn.microsoft.com/en-us/windows/win32/procthread/nested-jobs` and `https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects` (both upd. 2025-07-14)

- **Pre-nesting (verbatim):** "**Windows 7, Windows Server 2008 R2, Windows XP with SP3, Windows Server 2008, Windows Vista and Windows Server 2003:** A process can be associated with only one job. Jobs cannot be nested. **The ability to nest jobs was added in Windows 8 and Windows Server 2012.**"
- **Windows 8 is the entire nesting story:** every nested-job capability (multiple jobs, per-job resource limits, UI restrictions propagation, silent breakaway up the chain) is annotated "Windows 8 [desktop apps only] / Windows Server 2012". There is **no separate behaviour change attributed to Windows 8.1**.
- **Pre-Win8 assignment failure (verbatim):** "**Windows 7, Windows Server 2008 R2, Windows Server 2008 and Windows Vista:** If the process is being monitored by the Program Compatibility Assistant (PCA), it is placed into a compatibility job." and "**Windows 7 … Windows Server 2003:** The process must not already be assigned to a job; if it is, the function fails with `ERROR_ACCESS_DENIED`. **This behavior changed starting in Windows 8 and Windows Server 2012.**"
- **Nesting preconditions:** "If a process that is already in a job is added to another job, the jobs are nested by default if the system can form a valid job hierarchy and neither job sets UI limits (`SetInformationJobObject` with `JobObjectBasicUIRestrictions`)." — **a job with UI limits cannot be nested with others.**
- **Ordering rule:** "first assign all processes to the job at the root of the hierarchy, then assign a subset of processes to the immediate child job object… If processes are assigned to jobs in random order, at some point a child job will have processes that are not in its parent job. This is not allowed by nesting and it will cause `AssignProcessToJobObject` to fail."
- **Effective-limit rule (verbatim):** "For priority class, affinity, commit charge, per-process execution time limit, scheduling class limit, and working set minimum and maximum, the process inherits an effective limit which is the **most restrictive limit of all the jobs in its parent job chain**. For other resource limits, the process inherits limits from its **immediate job** in the hierarchy."
- **Active-process limit under nesting:** "If the job has an active process limit, and the limit would be exceeded by associating this process, `AssignProcessToJobObject` fails, and the specified process is terminated."
- **Terminating job under nesting:** "If the job or any of its parent jobs in the job chain is terminating when `AssignProcessToJob` is called, the function fails."
- **Terminal Services:** "All processes within a job must run within the same session as the job."
- **Access rights propagate down:** "If a job object is in a hierarchy of nested jobs, a caller with access to the job object implicitly has access to all of its child jobs in the hierarchy."

**WINDOWS 10 1709: NOT VERIFIED / NO SUCH STATEMENT EXISTS.**
- The nested-jobs page contains **no 1709 note at all**.
- Microsoft Learn's search API for `"version 1709" "job object"` returned no such change.
- The only 1709 item I found in the job area is a **kernel-mode** API: `PsGetParentSilo` — https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntddk/nf-ntddk-psgetparentsilo — "Retrieves the most immediate parent silo in the hierarchy for a given job object", min client "Windows 10, version 1709". That is WDK-only, not user-mode Win32.
- **Conclusion: whatever changed in 1709 is Silo-related and kernel-side; it is not documented on learn.microsoft.com as a user-mode nested-job or `JobObjectNestedLimitInformation` change. Report as ABSENT.**

### A.6 Breakaway / escape

- "If the job has the extended limit `JOB_OBJECT_LIMIT_BREAKAWAY_OK` and the parent process was created with the `CREATE_BREAKAWAY_FROM_JOB` flag, then child processes of the parent process are not associated with the job."
- "If the job has the extended limit `JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK`, then child processes of any parent process associated with the job are not associated with the job. **It is not necessary for parent processes to be created with the `CREATE_BREAKAWAY_FROM_JOB` flag.**"
- "If the job is nested, the breakaway settings of parent jobs in the hierarchy affect whether child processes are associated with another job in the hierarchy."
- **Containment recipe (verbatim):** "**Prevent breakaways of any kind by setting neither the `JOB_OBJECT_LIMIT_BREAKAWAY_OK` nor the `JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK` limit.** In this option, the tool can monitor the entire process tree. However, if a child process attempts to associate itself or another child process with a job by calling `AssignProcessToJobObject`, the call will fail."
- **`KILL_ON_JOB_CLOSE` + nesting (verbatim):** "if the job has the `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` flag specified, closing the last job object handle terminates all associated processes and then destroys the job object itself. If a nested job has the `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` flag specified, closing the last job object handle terminates all processes associated with the job and its child jobs in the hierarchy."
- **Escape by design (verbatim):** "(Child processes created using `Win32_Process.Create` are not associated with the job.)"

### A.7 Job object security & access rights

https://learn.microsoft.com/en-us/windows/win32/procthread/job-object-security-and-access-rights

Standard rights: `DELETE` `0x00010000L`, `READ_CONTROL` `0x00020000L`, `SYNCHRONIZE` `0x00100000L`, `WRITE_DAC` `0x00040000L`, `WRITE_OWNER` `0x00080000L`.

Job-specific rights:
| Constant | Value |
|---|---|
| `JOB_OBJECT_ALL_ACCESS` | `0x1F001F` |
| `JOB_OBJECT_ASSIGN_PROCESS` | `0x0001` |
| `JOB_OBJECT_SET_ATTRIBUTES` | `0x0002` |
| `JOB_OBJECT_QUERY` | `0x0004` |
| `JOB_OBJECT_TERMINATE` | `0x0008` |
| `JOB_OBJECT_SET_SECURITY_ATTRIBUTES` | `0x0010` — "This flag is not supported… **Support for this flag was removed in Windows Vista and Windows Server 2008.**" |

**Key limitation (verbatim):** "**You must set security limitations individually for each process associated with a job object, rather than setting them for the job object itself.**"

### A.8 "Job objects are NOT a security boundary" — NOT FOUND VERBATIM

**No Microsoft Learn page states in those words that job objects are not a security boundary.** The Job Objects page makes only a positive claim: "After a process is associated with a job, the association cannot be broken."

The closest verified Microsoft statements are all from the archived MS Security blog by David LeBlanc, **Practical Windows Sandboxing – Part 3** (last updated **2007-07-31**): https://learn.microsoft.com/en-us/archive/blogs/david_leblanc/practical-windows-sandboxing-part-3

- "We've said in many places that the desktop is a security boundary. Unfortunately, there's little real security within a desktop – and this isn't something unique to Windows – the X Window System has some of the same class of issues, though the details vary quite a bit."
- "**It would seem at first glance that the bits in the job object that control desktops ought to prevent this, but currently that's not the case.** So how can a desktop be a security boundary if there's no way to prevent a process from coming back? And once it does come back, `SetWindowsHook` means that the restricted process has just become very non-restricted." (`SetThreadDesktop` can return a thread to any desktop for which the process holds a handle; making another window station does not help because the process can call `SetProcessWindowStation`.)
- "The moral of the story is that excepting dirty tricks like John thought up, the desktop isn't truly a security boundary – what's the boundary is the window station, and to be precise, it's the logon ID."
- "With Vista, there's also some level of restrictions on window messages between integrity levels, and that may allow you to run a restricted app on the same desktop without too many opportunities for mayhem – `SetWindowHook` is blocked, along with a bunch of other things."
- The post names the job-object mechanism: "The job object can be used to prevent `SwitchDesktop`, which actually only keeps something from switching the desktop you see to that app's desktop, so that's not quite as useful as it first seems."

---

## TOPIC B — APPCONTAINER, LOW INTEGRITY, MIC

### B.1 Mandatory Integrity Control

https://learn.microsoft.com/en-us/windows/win32/secauthz/mandatory-integrity-control (upd. 2025-07-08)

- "Mandatory Integrity Control (MIC) provides a mechanism for controlling access to securable objects. This mechanism is **in addition to discretionary access control** and evaluates access **before** access checks against an object's DACL are evaluated."
- "For example, a principal with a low integrity level cannot write to an object with a medium integrity level, even if that object's DACL allows write access to the principal."
- "**Windows defines four integrity levels: low, medium, high, and system.** Standard users receive medium, elevated users receive high. Processes you start and objects you create receive your integrity level (medium or high) or low if the executable file's level is low; system services receive system integrity."
- "**Objects that lack an integrity label are treated as medium by the operating system**; this prevents low-integrity code from modifying unlabeled objects. Additionally, **Windows ensures that processes running with a low integrity level cannot obtain access to a process which is associated with an app container.**"
- "Any object without an integrity SID is treated as if it had medium integrity."
- "the new process is created with the **minimum of the user integrity level and the file integrity level**."
- Mandatory policy is expressed as `SYSTEM_MANDATORY_LABEL_NO_WRITE_UP` / `NO_READ_UP` / `NO_EXECUTE_UP`. "By default, the system creates every object with an access mask of `SYSTEM_MANDATORY_LABEL_NO_WRITE_UP`."
- The label is a `SYSTEM_MANDATORY_LABEL_ACE` in the object's **SACL**; the principal's integrity SID lives in its access token. "An access token may contain one or more integrity SIDs." `GetTokenInformation(TokenMandatoryPolicy)` reads the policy.
- **The page has NO "Integrity Levels" section and no `#integrity-levels` anchor** — the RIDs come from a different page (B.2).

### B.2 Integrity level RIDs

https://learn.microsoft.com/en-us/windows/win32/secauthz/well-known-sids (upd. 2024-11-25), verbatim table intro: "The following RIDs are used to specify mandatory integrity level."

| Constant | Value | Identifies |
|---|---|---|
| `SECURITY_MANDATORY_UNTRUSTED_RID` | `0x00000000` | Untrusted. |
| `SECURITY_MANDATORY_LOW_RID` | `0x00001000` | Low integrity. |
| `SECURITY_MANDATORY_MEDIUM_RID` | `0x00002000` | Medium integrity. |
| `SECURITY_MANDATORY_MEDIUM_PLUS_RID` | `SECURITY_MANDATORY_MEDIUM_RID` + `0x100` | Medium high integrity. |
| `SECURITY_MANDATORY_HIGH_RID` | `0x00003000` | High integrity. |
| `SECURITY_MANDATORY_SYSTEM_RID` | `0x00004000` | System integrity. |
| `SECURITY_MANDATORY_PROTECTED_PROCESS_RID` | `0x00005000` | Protected process. |

**SID strings — NOT quoted verbatim from any Microsoft page.** Authority 16 (`SECURITY_MANDATORY_SID_AUTHORITY`) is **not listed** on the well-known-sids page. The `S-1-16-<RID>` form is derived from the RID hex values above:
`S-1-16-0` Untrusted · `S-1-16-4096` Low (`0x1000`) · `S-1-16-8192` Medium (`0x2000`) · `S-1-16-12288` High (`0x3000`) · `S-1-16-16384` System (`0x4000`) · Medium Plus `0x2100` = 8448.
Mark this as **INFERRED**, not quoted.

SDDL aliases — https://learn.microsoft.com/en-us/windows/win32/secauthz/sid-strings (upd. 2023-09-26):
`LW` = `SDDL_ML_LOW` → `SECURITY_MANDATORY_LOW_RID` ("Windows Server 2003: Not available."); `ME` = `SDDL_ML_MEDIUM`; `HI` = `SDDL_ML_HIGH`; `SI` = `SDDL_ML_SYSTEM`; `MP` = `SDDL_ML_MEDIUM_PLUS`. **No SDDL alias exists for UNTRUSTED.**
Also from that page: `AC` = `SDDL_ALL_APP_PACKAGES` → "All applications running in an app package context. The corresponding RID is `SECURITY_BUILTIN_PACKAGE_ANY_PACKAGE`."; `RC` = `SDDL_RESTRICTED_CODE` → "This is a restricted token created using the `CreateRestrictedToken` function."; `OW` = `SDDL_OWNER_RIGHTS`.
Identifier authorities on well-known-sids: `SECURITY_NULL_SID_AUTHORITY` `0` → `S-1-0`, `SECURITY_WORLD_SID_AUTHORITY` `1` → `S-1-1`, `SECURITY_LOCAL_SID_AUTHORITY` `2` → `S-1-2`, `SECURITY_CREATOR_SID_AUTHORITY` `3` → `S-1-3`, `SECURITY_NT_AUTHORITY` `5` → `S-1-5`.
SID notation is `S-R-I-S-S`, e.g. `S-1-1-0` for Everyone.

### B.3 `SetTokenInformation` and the integrity/elevation token types

**`SetTokenInformation`** — securitybaseapi.h, Advapi32, min client Windows XP
https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-settokeninformation (upd. 2025-02-19)
```c
BOOL SetTokenInformation(
  [in] HANDLE                  TokenHandle,
  [in] TOKEN_INFORMATION_CLASS TokenInformationClass,
  [in] LPVOID                  TokenInformation,
  [in] DWORD                   TokenInformationLength);
```
- "The information that this function sets replaces existing information. The calling process must have appropriate access rights to set the information."
- "**Token-type information can be set only when an access token is created.**"

**`TOKEN_MANDATORY_LABEL`** — winnt.h, min client Windows Vista
https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-token_mandatory_label (upd. 2024-02-22)
```c
typedef struct _TOKEN_MANDATORY_LABEL { SID_AND_ATTRIBUTES Label; } TOKEN_MANDATORY_LABEL, *PTOKEN_MANDATORY_LABEL;
```

**`TOKEN_ELEVATION_TYPE`** — winnt.h, min client Windows Vista
https://learn.microsoft.com/en-us/windows/win32/api/winnt/ne-winnt-token_elevation_type (upd. 2024-02-22)
```c
typedef enum _TOKEN_ELEVATION_TYPE {
  TokenElevationTypeDefault = 1,
  TokenElevationTypeFull,
  TokenElevationTypeLimited
} TOKEN_ELEVATION_TYPE, *PTOKEN_ELEVATION_TYPE;
```
`TokenElevationTypeDefault` = 1 "The token does not have a linked token." · `TokenElevationTypeFull` = 2 "The token is an elevated token." · `TokenElevationTypeLimited` = 3 "The token is a limited token."

**`TokenChildProcessFlags` = ordinal 45** — there is **NO `TOKEN_CHILD_PROCESS_FLAGS` page on learn.microsoft.com**. Only the ordinal is documented, in `TOKEN_INFORMATION_CLASS`.

**`TOKEN_INFORMATION_CLASS`** (ordinals verified from the enum page) — https://learn.microsoft.com/en-us/windows/win32/api/winnt/ne-winnt-token_information_class (upd. 2023-07-25)

Relevant members: `TokenUser`=1, `TokenGroups`=2, `TokenPrivileges`=3, `TokenOwner`=4, `TokenPrimaryGroup`=5, `TokenDefaultDacl`=6, `TokenSource`=7, `TokenType`=8, `TokenImpersonationLevel`=9, `TokenStatistics`=10, `TokenRestrictedSids`=11, `TokenSessionId`=12, `TokenGroupsAndPrivileges`=13, `TokenSessionReference`=14, `TokenSandBoxInert`=15, `TokenAuditPolicy`=16, `TokenOrigin`=17, **`TokenElevationType`=18**, `TokenLinkedToken`=19, `TokenElevation`=20, `TokenHasRestrictions`=21, `TokenAccessInformation`=22, `TokenVirtualizationAllowed`=23, `TokenVirtualizationEnabled`=24, **`TokenIntegrityLevel`=25**, `TokenUIAccess`=26, `TokenMandatoryPolicy`=27, `TokenLogonSid`=28, **`TokenIsAppContainer`=29**, `TokenCapabilities`=30, `TokenAppContainerSid`=31, `TokenAppContainerNumber`=32, `TokenUserClaimAttributes`=33, `TokenDeviceClaimAttributes`=34, `TokenRestrictedUserClaimAttributes`=35, `TokenRestrictedDeviceClaimAttributes`=36, `TokenDeviceGroups`=37, `TokenRestrictedDeviceGroups`=38, `TokenSecurityAttributes`=39, `TokenIsRestricted`=40, `TokenProcessTrustLevel`=41, `TokenPrivateNameSpace`=42, `TokenSingletonAttributes`=43, `TokenBnoIsolation`=44, **`TokenChildProcessFlags`=45**, `TokenIsLessPrivilegedAppContainer`=46, `TokenIsSandboxed`=47, `TokenIsAppSilo`=48, `TokenLoggingInformation`=49, `TokenLearningMode`=50, `TokenIsSystemManagedAdmin`=51, `TokenIsInstaller`=52, `TokenHasTamperProtection`=53, `TokenAppIdentitySid`=54, `TokenAppInstanceSid`=55, `TokenAppSuiteSid`=56, `TokenEntitlements`=57, `TokenAgentId`=58, `MaxTokenInfoClass`.

Doc notes:
- `TokenIntegrityLevel` — "The buffer receives a `TOKEN_MANDATORY_LABEL` structure that specifies the token's integrity level."
- `TokenIsAppContainer` — "The buffer receives a DWORD value that is nonzero if the token is an app container token. Any callers who check the `TokenIsAppContainer` and have it return 0 should also verify that the caller token is not an identify level impersonation token. If the current token is not an app container but is an identity level token, you should return **AccessDenied**." (numeric 29 independently corroborated by Microsoft's own C# sample on the AppContainer page AND by cpython gh-134607.)
- `TokenAppContainerSid` — returns `TOKEN_APPCONTAINER_INFORMATION`; "If the token is not associated with an app container, the `TokenAppContainer` member … points to **NULL**."
- `TokenIsLessPrivilegedAppContainer` — "Refers to a Least Privileged AppContainer (LPAC). An LPAC is effectively an AppContainer that's disregarded by the `ALL_APPLICATION_PACKAGES` SID. … In scenarios where you want a process running with no rights to any resources except what you explicitly grant (for example, **a web browser sandboxing a child worker process**), an AppContaoiner [sic] has too much access to the system because of `ALL_APPLICATION_PACKAGES`. … You can create an LPAC only imperatively via APIs; not declaratively via `appxmanifest.xml`."

### B.4 AppContainer — model, isolation properties, capabilities

**Overview** — https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation (upd. 2025-07-08)
- "Isolation is the primary goal of an AppContainer execution environment. By isolating an application from unneeded resources and other applications, opportunities for malicious manipulation are minimized. **Granting access based upon least-privilege** prevents applications and users from accessing resources beyond their rights."
- "Most vulnerabilities in Windows start with the application… Even if vulnerability in an app is exploited, **the app cannot access resources beyond what is granted to the AppContainer. Malicious apps cannot take over the rest of the machine.**"
- Credential isolation: "the AppContainer prevents the use of user credentials to gain access to resources or login to other environments."
- Device isolation: sensors (camera, microphone, GPS) and "money pumps (3G/4G, dial phone)" blocked by default. "**Some resources, such as keyboard and mouse, are always available to the AppContainer** and resident application." Some resources use "brokers".
- File isolation: "An application always has access to the memory resident files created specifically for that AppContainer."
- Process isolation: "Sandboxing the application kernel objects, the AppContainer environment prevents the application from influencing, or being influenced by, other application processes."
- Window isolation: "prevents the application from affecting other application interfaces."

**Legacy-app page** — https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-for-legacy-applications- (**note the trailing hyphen in the URL**; upd. 2023-07-25)
- "The AppContainer environment is a restrictive process execution environment that can be used for legacy apps in order to provide resource security. An AppContainer app's process and its child processes run inside a lightweight app container where they can access only the resources that are specifically granted to them. And they're isolated using file system and registry virtualization."
- "AppContainer was originally named **_LowBox_** (prior to the release of Windows 8). That legacy name can be seen in API names such as **`NtCreateLowBoxToken`**."
- "When an unpackaged process running in an app container calls **CreateProcess**, the child process typically inherits the parent's token. That token includes the integrity level (IL) and app container info. **It's best not to think of a single axis with the values elevated/medium/low/appContainer on it. Instead, being or not being in an app container is a second and orthogonal property.** That said, if you _are_ in an app container, then the integrity level (IL) is always _low_."
- "Most unpackaged apps that used the low integrily [sic] level now use AppContainer as a better way to provide a constrained execution environment."
- "user identity is protected by using a unique identity that is a concatenation of the user and the app; and resources are granted using a least-privilege model."
- Microsoft's own detection sample calls `GetTokenInformation(..., TokenIsAppContainer /* =29 */, ...)`.

**Launching** — https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer (upd. 2025-09-03)
- "AppContainers are a security feature introduced in **Windows 8** to enhance the isolation and control of application processes."
- "**Capability SIDs serve as unique and immutable identifiers for capabilities.** A capability represents an unforgeable token of authority that grants an application access to resources (for example, documents, cameras, and locations)."
- "For example, without the _network_ capability, an AppContainer cannot access the network, without the _webcam_ capability it can't access a camera. AppContainer SIDs (Package and Capability SIDs) are **separate from the traditional user and group SIDs** with both portions of the token being required to grant access… **the permitted access is the intersection of that granted by the user/group SIDs and AppContainer SIDs** so if the User has full access, but the AppContainer only has read access, the AppContainer can only be granted read access."
- "**AppContainers run with a Low Integrity Level (IL)**, which further limits their ability to interact with higher-integrity objects on the system. However, if a resource has a mandatory label of Medium IL or lower and the DACL grants access through to the AppContainer (through a Package SID or Capability SID) then the AppContainer can read, write, or execute depending on the access granted to both principals in the DACL."
- "**Regular AppContainers are granted access to certain system files/directories, common registry keys and COM objects**, however, LPAC needs specific capabilities to access resources that regular AppContainers can access. … For example, **LPAC cannot open any keys in the registry unless it has the _registryRead_ capability and cannot use COM unless it has the _lpacCom_ capability.**"
- Capability SID derivation: `DeriveCapabilitySidsFromName(CapabilityName, &GroupSids, &GroupSidCount, &CapabilitySids, &CapabilitySidCount)`; "since Group SIDs are only used for services and the API only ever returns a single capability."
- Profile: `CreateAppContainerProfile`; per-app folder via `LOCALAPPDATA` or `GetAppContainerFolderPath`; `TEMP`/`TMP` rerouted. Example paths: `LOCALAPPDATA=C:\Users\TestUser\AppData\Local\Packages\TestAppContainer\AC`, `TEMP=...\AC\Temp`, `TMP=...\AC\Temp`.
- Launch recipe: `InitializeProcThreadAttributeList` → fill `SECURITY_CAPABILITIES{AppContainerSid, Capabilities, CapabilityCount, Reserved=0}` → `UpdateProcThreadAttribute(list, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES, &sc, sizeof(sc), NULL, NULL)` → `si.StartupInfo.cb = sizeof(si); si.lpAttributeList = AttributeList;` → `CreateProcess(NULL, path, …, EXTENDED_STARTUPINFO_PRESENT, …)`.
- LPAC additionally sets `AllApplicationPackagesPolicy = PROCESS_CREATION_ALL_APPLICATION_PACKAGES_OPT_OUT;` with `PROC_THREAD_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY` (this attribute is **absent** from the `UpdateProcThreadAttribute` reference table).
- Implementation model (from the profile doc): "An AppContainer is implemented by adding new information to the process token, changing **`SeAccessCheck()`** so that all legacy, unmodified access control list (ACL) objects block access requests from AppContainer processes by default, and re-ACL objects that should be available to AppContainers."

### B.5 AppContainer userenv APIs (verified)

**`SECURITY_CAPABILITIES`** — winnt.h, min client Windows 8
https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-security_capabilities (upd. 2024-02-22)
```c
typedef struct _SECURITY_CAPABILITIES {
  PISID               AppContainerSid;
  PSID_AND_ATTRIBUTES Capabilities;
  DWORD               CapabilityCount;
  DWORD               Reserved;
} SECURITY_CAPABILITIES, *PSECURITY_CAPABILITIES, *LPSECURITY_CAPABILITIES;
```
`Reserved` — "This member is reserved. Do not use it."

**`CreateAppContainerProfile`** — userenv.h / Userenv.lib, min client **Windows 8 [desktop apps only]**
https://learn.microsoft.com/en-us/windows/win32/api/userenv/nf-userenv-createappcontainerprofile (upd. 2024-11-27)
```c
USERENVAPI HRESULT CreateAppContainerProfile(
  [in]  PCWSTR               pszAppContainerName,
  [in]  PCWSTR               pszDisplayName,
  [in]  PCWSTR               pszDescription,
  [in]  PSID_AND_ATTRIBUTES  pCapabilities,
  [in]  DWORD                dwCapabilityCount,
  [out] PSID                *ppSidAppContainerSid);
```
Name ≤64 chars matching `\[-\_. A-Za-z0-9\]+`; display name ≤512; description ≤2048. Output SID must be freed with `FreeSid`. Returns `S_OK`, `E_ACCESSDENIED` ("The caller doesn't have permission to create the profile."), `HRESULT_FROM_WIN32(ERROR_ALREADY_EXISTS)`, `E_INVALIDARG`. "The function creates a profile for the current user. To create a profile on behalf of another user, you must impersonate that user."

**`DeriveAppContainerSidFromAppContainerName`** — userenv.h, min client Windows 8
https://learn.microsoft.com/en-us/windows/win32/api/userenv/nf-userenv-deriveappcontainersidfromappcontainername (upd. 2024-02-22)
```c
USERENVAPI HRESULT DeriveAppContainerSidFromAppContainerName([in] PCWSTR pszAppContainerName, [out] PSID *ppsidAppContainerSid);
```
"Gets the SID of the specified profile." `ppsidAppContainerSid` "must be freed using the FreeSid function." Returns `S_OK` / `E_INVALIDARG`.

**`DeleteAppContainerProfile`** — userenv.h, min client Windows 8
https://learn.microsoft.com/en-us/windows/win32/api/userenv/nf-userenv-deleteappcontainerprofile (upd. 2024-02-22)
```c
USERENVAPI HRESULT DeleteAppContainerProfile([in] PCWSTR pszAppContainerName);
```
"**Note** Deleting a non-existent profile returns success." Returns **`HRESULT_FROM_WIN32(ERROR_NOT_SUPPORTED) "If the method is called from within an app container."** — i.e. a sandboxed process cannot delete its own profile. Also `S_OK` / `E_INVALIDARG`.

**`CreateAppContainerToken` — NOT DOCUMENTED ON LEARN.** `nf-userenv-createappcontainertoken` returns HTTP 404 and Learn's search API returns `count: 0`. It exists only in the SDK header (`appmodelapi.h`). **UNVERIFIED.**

**`IsProcessInIsolatedContainer` — wrong namespace.** Not under `userenv`; the live page is in **`isolatedapplauncher.h`** / **OneCore.Lib**:
https://learn.microsoft.com/en-us/windows/win32/api/isolatedapplauncher/nf-isolatedapplauncher-isprocessinisolatedcontainer (upd. 2025-10-31)
```c
HRESULT IsProcessInIsolatedContainer([out] BOOL *isProcessInIsolatedContainer);
```
"Determines if a process is running in an isolated container." Remarks: **"Warning — This is a deprecated API."**

### B.6 Capability SIDs

https://learn.microsoft.com/en-us/windows/win32/secauthz/capability-sid-constants (upd. 2021-01-07, winnt.h, min client Windows 8)
"Capability SIDs are used to grant access to specific resources."
Constants: `SECURITY_CAPABILITY_INTERNET_CLIENT` `0x00000001L`; `SECURITY_CAPABILITY_INTERNET_CLIENT_SERVER` `0x00000002L`; `SECURITY_CAPABILITY_PRIVATE_NETWORK_CLIENT_SERVER` `0x00000003L`; `SECURITY_CAPABILITY_PICTURES_LIBRARY` `0x00000004L`; `SECURITY_CAPABILITY_VIDEOS_LIBRARY` `0x00000005L`; `SECURITY_CAPABILITY_MUSIC_LIBRARY` `0x00000006L`; `SECURITY_CAPABILITY_DOCUMENTS_LIBRARY` `0x00000007L`; `SECURITY_CAPABILITY_ENTERPRISE_AUTHENTICATION` `0x00000008L`; `SECURITY_CAPABILITY_SHARED_USER_CERTIFICATES` `0x00000009L`; `SECURITY_CAPABILITY_REMOVABLE_STORAGE` `0x0000000AL`.

**Exact SID construction quote:** "When constructing a capability SID, you need to include the package authority, `SECURITY_APP_PACKAGE_AUTHORITY {0,0,0,0,0,15}`, in the call to the `AllocateAndInitializeSid` function. Additionally, you need the base RID and RID count for the built-in capabilities, `SECURITY_CAPABILITY_BASE_RID` (**0x00000003L**) and `SECURITY_BUILTIN_CAPABILITY_RID_COUNT` (**2L**)."
→ capability SIDs live in the **`S-1-15-3-*`** namespace (authority 15, base RID 3). The literal string `S-1-15-3` is **not printed on the page** — it is the composition.

**Win32k / arbitrary-UI limitations — NOT VERIFIED.** No Microsoft Learn page was found stating that AppContainer apps cannot show arbitrary UI or lack Win32k. Learn semantic search for these terms returned only unrelated marketing pages. The closest *verified* adjacent facts are:
- `PROCESS_CREATION_MITIGATION_POLICY_WIN32K_SYSTEM_CALL_DISABLE_ALWAYS_ON` (`0x00000001 << 28`) — "prevents a process from making Win32k calls" (opt-in mitigation, **not** an automatic AppContainer property).
- AppContainer window isolation: "prevents the application from affecting other application interfaces."
- AppContainer device isolation: keyboard/mouse are "always available".

### B.7 Process creation APIs

**`CreateProcessAsUserW`** — processthreadsapi.h, Advapi32, min client **Windows XP [desktop apps only]**. The requested URL `nf-processthreadsapi-createprocessasusera` does not exist as given; the function is `CreateProcessAsUserW` (`…A` is referenced but has no separate page).
https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createprocessasuserw (upd. 2023-02-09)
```c
BOOL CreateProcessAsUserW(
  [in, optional]      HANDLE                hToken,
  [in, optional]      LPCWSTR               lpApplicationName,
  [in, out, optional] LPWSTR                lpCommandLine,
  [in, optional]      LPSECURITY_ATTRIBUTES lpProcessAttributes,
  [in, optional]      LPSECURITY_ATTRIBUTES lpThreadAttributes,
  [in]                BOOL                  bInheritHandles,
  [in]                DWORD                 dwCreationFlags,
  [in, optional]      LPVOID                lpEnvironment,
  [in, optional]      LPCWSTR               lpCurrentDirectory,
  [in]                LPSTARTUPINFOW        lpStartupInfo,
  [out]               LPPROCESS_INFORMATION lpProcessInformation);
```
- "Typically, the process that calls the CreateProcessAsUser function must have the **`SE_INCREASE_QUOTA_NAME`** privilege and may require **`SE_ASSIGNPRIMARYTOKEN_NAME`** if the token is not assignable. If this function fails with **`ERROR_PRIVILEGE_NOT_HELD` (1314)**, use the `CreateProcessWithLogonW` function instead."
- `hToken` "must have the **`TOKEN_QUERY`, `TOKEN_DUPLICATE`, and `TOKEN_ASSIGN_PRIMARY`** access rights."
- "**If _hToken_ is a restricted version of the caller's primary token, the SE_ASSIGNPRIMARYTOKEN_NAME privilege is not required.** If the necessary privileges are not already enabled, CreateProcessAsUser enables them for the duration of the call."
- "**Terminal Services:** The process is run in the session specified in the token." (unlike `CreateProcessWithTokenW`)
- "**CreateProcessAsUser must be able to open the primary token of the calling process with the TOKEN_DUPLICATE and TOKEN_IMPERSONATE access rights.**"
- "**By default, CreateProcessAsUser creates the new process on a noninteractive window station with a desktop that is not visible and cannot receive user input.** To enable user interaction with the new process, you must specify the name of the default interactive window station and desktop, `winsta0\default`, in the `lpDesktop` member of the STARTUPINFO structure. In addition, before calling CreateProcessAsUser, you must change the discretionary access control list (DACL) of both the default interactive window station and the default desktop."
- "**CreateProcessAsUser does not load the specified user's profile into the HKEY_USERS registry key.**"
- By default it resolves `lpApplicationName`/image in the **caller's** security context — use `ImpersonateLoggedOnUser` first if you want the target user's context (documented binary-planting risk with "Program.exe").
- **Attribute-list path (verbatim):** `lpStartupInfo` may be `STARTUPINFO` or `STARTUPINFOEX`; "To set extended attributes, use a `STARTUPINFOEX` structure and specify **`EXTENDED_STARTUPINFO_PRESENT`** in the dwCreationFlags parameter." → this is how `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES` / `JOB_LIST` / `MITIGATION_POLICY` reach the child.

**`CreateProcessWithTokenW` — EXISTS**, and its header is **winbase.h** (canonical page lives under `/win32/api/winbase/`, not `processthreadsapi/`). Advapi32, min client **Windows Vista [desktop apps only]**, `_WIN32_WINNT` ≥ 0x0500.
https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-createprocesswithtokenw
```c
BOOL CreateProcessWithTokenW(
  [in]           HANDLE                hToken,
  [in]           DWORD                 dwLogonFlags,
  [in, optional] LPCWSTR               lpApplicationName,
  [in, out, optional] LPWSTR           lpCommandLine,
  [in]           DWORD                 dwCreationFlags,
  [in, optional] LPVOID                lpEnvironment,
  [in, optional] LPCWSTR               lpCurrentDirectory,
  [in]           LPSTARTUPINFOW        lpStartupInfo,
  [out]          LPPROCESS_INFORMATION lpProcessInformation);
```
- "The process that calls CreateProcessWithTokenW must have the **`SE_IMPERSONATE_NAME`** privilege."
- `dwLogonFlags`: `LOGON_WITH_PROFILE` `0x00000001`, `LOGON_NETCREDENTIALS_ONLY` `0x00000002`.
- "**Terminal Services:** The caller's process always runs in the caller's session, **not in the session specified in the token**. To run a process in the session specified in the token, use the `CreateProcessAsUser` function."
- `lpCommandLine` max **1024 characters** (vs 32 767 for `CreateProcessAsUserW`).
- "If the `lpDesktop` member is NULL or an empty string, the new process inherits the desktop and window station of its parent process. **The function adds permission for the specified user account to the inherited window station and desktop.**"
- "By default, CreateProcessWithTokenW does not load the specified user's profile into the HKEY_USERS registry key."

### B.8 `PROC_THREAD_ATTRIBUTE_*` — exact names

https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute (upd. 2022-11-01), processthreadsapi.h, min client Windows Vista
```c
BOOL UpdateProcThreadAttribute(
  [in, out]       LPPROC_THREAD_ATTRIBUTE_LIST lpAttributeList,
  [in]            DWORD                        dwFlags,
  [in]            DWORD_PTR                    Attribute,
  [in]            PVOID                        lpValue,
  [in]            SIZE_T                       cbSize,
  [out, optional] PVOID                        lpPreviousValue,
  [in, optional]  PSIZE_T                      lpReturnSize);
```
- `dwFlags` "reserved and must be zero"; `lpPreviousValue`/`lpReturnSize` "reserved and must be NULL".
- "**This value must persist until the attribute list is destroyed** using the `DeleteProcThreadAttributeList` function."

| Attribute | Type | Min client (doc) |
|---|---|---|
| `PROC_THREAD_ATTRIBUTE_GROUP_AFFINITY` | `GROUP_AFFINITY` | Windows 7 / Server 2008 R2 |
| `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` | array of handles | Windows Vista |
| `PROC_THREAD_ATTRIBUTE_IDEAL_PROCESSOR` | `PROCESSOR_NUMBER` | Windows 7 / Server 2008 R2 |
| `PROC_THREAD_ATTRIBUTE_MACHINE_TYPE` | `WORD` | **Windows 11 and newer** |
| **`PROC_THREAD_ATTRIBUTE_MITIGATION_POLICY`** | `DWORD`/`DWORD64` | Windows 7 / Server 2008 R2 |
| `PROC_THREAD_ATTRIBUTE_PARENT_PROCESS` | `HANDLE` | Windows Vista |
| `PROC_THREAD_ATTRIBUTE_PREFERRED_NODE` | `USHORT` | Windows 7 / Server 2008 R2 ("Not supported in Windows 11 and newer") |
| `PROC_THREAD_ATTRIBUTE_UMS_THREAD` | `PVOID` | ("Not supported in Windows 11 and newer") |
| **`PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES`** | `SECURITY_CAPABILITIES` | **Windows 8 / Server 2012** |
| `PROC_THREAD_ATTRIBUTE_PROTECTION_LEVEL` | `DWORD` (`PROTECTION_LEVEL_SAME`) | Windows 8.1 / Server 2012 R2 (needs `CREATE_PROTECTED_PROCESS`) |
| `PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY` | `DWORD` | Windows 10 / Server 2016 |
| `PROC_THREAD_ATTRIBUTE_DESKTOP_APP_POLICY` | `DWORD` | Windows 10 v1703 / Server 1709 |
| **`PROC_THREAD_ATTRIBUTE_JOB_LIST`** | array of job handles | **Windows 10 / Server 2016** |
| `PROC_THREAD_ATTRIBUTE_ENABLE_OPTIONAL_XSTATE_FEATURES` | `DWORD64` | Windows 11 / Server 2022 |

**`PROC_THREAD_ATTRIBUTE_MITIGATION_POLICY` (verbatim):** "The _lpValue_ parameter is a pointer to a **DWORD** or **DWORD64** that specifies the exploit mitigation policy for the child process. Starting in Windows 10, version 1703, this parameter can also be a pointer to a two-element **DWORD64** array. **The specified policy overrides the policies set for the application and the system and cannot be changed after the child process starts running.**"

**`PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES` (verbatim):** "The _lpValue_ parameter is a pointer to a `SECURITY_CAPABILITIES` structure that defines the security capabilities of an app container. **If this attribute is set the new process will be created as an AppContainer process.** Supported in Windows 8 and newer and Windows Server 2012 and newer."

**`PROC_THREAD_ATTRIBUTE_JOB_LIST` (verbatim):** "The _lpValue_ parameter is a pointer to a **list of job handles to be assigned to the child process, in the order specified.** Supported in Windows 10 and newer and Windows Server 2016 and newer."

**`PROC_THREAD_ATTRIBUTE_HANDLE_LIST`:** "These handles must be created as inheritable handles and must not include pseudo handles such as those returned by the `GetCurrentProcess` or `GetCurrentThread` function." (plus pass `TRUE` for `bInheritHandles`)

> **⚠ There is NO `PROC_THREAD_ATTRIBUTE_APP_CONTAINER` constant.** The AppContainer mechanism uses `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES`. (`PROC_THREAD_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY` is used by Microsoft's own LPAC sample but is **absent** from this table.)

Mitigation bits (exact, as documented on the same page):
`PROCESS_CREATION_MITIGATION_POLICY_DEP_ENABLE` `0x00000001` · `DEP_ATL_THUNK_ENABLE` `0x00000002` · `SEHOP_ENABLE` `0x00000004` · `FORCE_RELOCATE_IMAGES_ALWAYS_ON` `0x00000001<<8` · `HEAP_TERMINATE_ALWAYS_ON` `0x00000001<<12` · `BOTTOM_UP_ASLR_ALWAYS_ON` `0x00000001<<16` · `HIGH_ENTROPY_ASLR_ALWAYS_ON` `0x00000001<<20` · `STRICT_HANDLE_CHECKS_ALWAYS_ON` `0x00000001<<24` · **`WIN32K_SYSTEM_CALL_DISABLE_ALWAYS_ON` `0x00000001<<28`** · `EXTENSION_POINT_DISABLE_ALWAYS_ON` `0x00000001<<32` · `CONTROL_FLOW_GUARD_ALWAYS_ON` `0x00000001ui64<<40` · `PROCESS_CREATION_MITIGATION_POLICY2_STRICT_CONTROL_FLOW_GUARD_ALWAYS_ON` `0x00000001ui64<<8` · `PROCESS_CREATION_MITIGATION_POLICY2_RESTRICT_INDIRECT_BRANCH_PREDICTION_ALWAYS_ON` `0x00000001ui64<<16` (Win10 1709) · `…2_SPECULATIVE_STORE_BYPASS_DISABLE_ALWAYS_ON` `0x00000001ui64<<24` (1809) · `…2_PROHIBIT_DYNAMIC_CODE_ALWAYS_ON` `0x00000001ui64<<36` · `…2_BLOCK_NON_MICROSOFT_BINARIES_ALWAYS_ON` `0x00000001ui64<<44` · `…2_FONT_DISABLE_ALWAYS_ON` `0x00000001ui64<<48` · `IMAGE_LOAD_NO_REMOTE_ALWAYS_ON` `0x00000001ui64<<52` · **`IMAGE_LOAD_NO_LOW_LABEL_ALWAYS_ON` `0x00000001ui64<<56`** · `IMAGE_LOAD_PREFER_SYSTEM32_ALWAYS_ON` `0x00000001ui64<<60` · `…2_FSCTL_SYSTEM_CALL_DISABLE_ALWAYS_ON` `0x00000001ui64<<56` (Win10 2004).

Child-process policy bits (verbatim, including the critical caveat):
- "`PROCESS_CREATION_CHILD_PROCESS_RESTRICTED` `0x01` — The process being created is not allowed to create child processes. This restriction becomes a property of the token as which the process runs. **It should be noted that this restriction is only effective in sandboxed applications (such as AppContainer) which ensure privileged process handles are not accessible to the process.** For example, if a process restricting child process creation is able to access another process handle with `PROCESS_CREATE_PROCESS` or `PROCESS_VM_WRITE` access rights, then it may be possible to bypass the child process restriction."
- "`PROCESS_CREATION_CHILD_PROCESS_OVERRIDE` `0x02` — The process being created is allowed to create a child process, if it would otherwise be restricted. You can only specify this value if the process that is creating the new process is not restricted."

---

## TOPIC C — CPYTHON ON GITHUB

Mined via the GitHub REST search API (unauthenticated; hit a 403 rate limit near the end).

### `repo:python/cpython appcontainer` → **total_count: 4** (1 false positive)

| # | URL | State | One-line summary |
|---|---|---|---|
| 1 | https://github.com/python/cpython/issues/134587 | **OPEN**, [type-bug, stdlib], 2025-05-23 | "mkdtemp() created directories no longer allows for writing files when running under a Windows AppContainer in 3.12.4 (but works under 3.12.3)" |
| 2 | https://github.com/python/cpython/pull/134607 | **OPEN draft**, [stale], 2025-05-24 | Suggested fix for #134587: detect AppContainer via ctypes `GetTokenInformation(TokenIsAppContainer = 29)` and grant the AppContainer SID full control via `whoami /user` + `icacls` |
| 3 | https://github.com/python/cpython/pull/148804 | **OPEN**, [awaiting review, stale], 2026-04-20 | Fix `os.mkdir(mode=0o700)` under Windows AppContainer by appending the AppContainer SID to the SDDL |
| 4 | https://github.com/python/cpython/issues/78765 | closed | FALSE POSITIVE — macOS IDLE subprocess |

**Issue #134587 in detail (the single most relevant finding):** the reporter built a `StartAppContainer.cpp` launcher using `CreateAppContainerProfile` / `DeriveAppContainerSidFromAppContainerName` / `SetEntriesInAclW` + `SetNamedSecurityInfoW` + `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES` + `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` + `EXTENDED_STARTUPINFO_PRESENT`, then ran **the Windows embeddable distribution** `python-3.12.3-embed-amd64\python.exe` and `python-3.12.4-embed-amd64\python.exe` inside the container. Result:
```
PermissionError: [Errno 13] Permission denied:
'C:\Users\UserName\AppData\Local\Packages\testpythonappcontainer\AC\Temp\tmp2sy87dk4\tempfile.txt'
```
> **This is direct primary evidence that the Windows embeddable Python distribution DOES start and execute code inside an AppContainer, and that it worked in 3.12.3 but broke in 3.12.4.**

The reporter also states: "AppContainer processes get their temp files redirected to `%LOCALAPPDATA%\Packages\[PackageName]\AC\Temp`. When an AppContainer gets created by the system, `%LOCALAPPDATA%\Packages\[PackageName]\AC` is explicitly ACL-ed to allow Inherited Full Control of the SID associated with the AppContainer," and attributes the regression to https://github.com/python/cpython/issues/118486 "where the temp directory created with 700 is explicitly no longer inheriting the permissions from their parent."

PR #148804 adds: "In gh-118773, which was a follow up to gh-118488, an SDDL was used to grant a directory created via `os.mkdir` with mode=0o700 owner, admin, and system control. **However, when running under a Windows AppContainer, objects must ALSO allow access for the AppContainer SID.**"

### `repo:python/cpython "low integrity"` → **total_count: 2**

| # | URL | State | One-line summary |
|---|---|---|---|
| 4 | https://github.com/python/cpython/issues/70127 (bpo-25939) | **CLOSED 2016-09-08, resolution "fixed"**, [OS-windows, extension-modules, type-crash] | "`_ssl.enum_certificates()` fails with `ERROR_ACCESS_DENIED` if `python.exe` run with low integrity level" |
| 5 | https://github.com/python/cpython/issues/86212 (bpo-42046) | CLOSED 2020-10-16, resolution **"not a bug"** | "Unable to write to file without elevated privileges" — low evidentiary value |

Issue #70127 detail: opened 2015-12-24 by `yan12125`; attachments included `lower_integrity_level.c`, `open-system-store-readonly.patch`, `test-ssl-with-lower-integrity-level.patch`, `integrity_level.py` (a helper that lowers the token's integrity level). Nosy included `eryksun`, `tiran`, `steve.dower`. **This is evidence that CPython at LOW INTEGRITY could not read the Windows certificate store through `_ssl`** — i.e. TLS/network is broken under low IL unless the store is made accessible. Affects Python 2.7 / 3.4 / 3.5 / 3.6.

### `repo:python/cpython WDAC` → **total_count: 0**
> **Explicitly: there is NO WDAC-related issue in python/cpython.**

### Not found / unverified
- **PyInstaller-frozen Python at low integrity / AppContainer: UNVERIFIED — no such issue found.** Nothing in `appcontainer` or `"low integrity"` mentions PyInstaller, cx_Freeze, Nuitka, or any frozen bundler.
- **Qt / PySide / PyQt inside AppContainer or at low integrity: UNVERIFIED — no such issue found.**
- **Job objects + Python (any): UNVERIFIED — no cpython issue found.**
- `gh-118486`, `gh-118773`, `gh-118488` — referenced inside #134587 / #148804 but I could not fetch them directly (HTTP 403, GitHub API rate limit). Their titles are inferred from the referencing text only.
- No CPython issue was found that states whether a **low-integrity (without AppContainer)** child can import third-party C extensions, spawn subprocesses, or open sockets.

---

## CONSOLIDATED LIST OF WHAT COULD **NOT** BE VERIFIED

1. **Any Microsoft statement that job objects are not a security boundary / can be circumvented.** Not present on learn.microsoft.com. Only the 2007 archived MS blog statements about *desktops* (quoted in A.8) are available.
2. **`JobObjectNestedLimitInformation`** — undocumented on Learn; its ordinal 10 is missing from both `JOBOBJECTINFOCLASS` tables. Existence, signature and semantics are unverified against Microsoft documentation.
3. **Any Windows 10 1709 nested-job or `SetInformationJobObject` behaviour change.** The only 1709 job item found is the kernel-only `PsGetParentSilo`.
4. **The literal SID strings `S-1-16-0/4096/8192/12288/16384`** are inferred from the documented RID values; authority 16 is not listed on the well-known-sids page.
5. **`CreateAppContainerToken`** — no Learn page exists (404 and search count 0).
6. **`TOKEN_CHILD_PROCESS_FLAGS` enum values** — only the ordinal 45 exists in `TOKEN_INFORMATION_CLASS`; no enum page on Learn.
7. **`PROC_THREAD_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY`** and `PROCESS_CREATION_ALL_APPLICATION_PACKAGES_OPT_OUT` — used in Microsoft's LPAC sample code but not in the `UpdateProcThreadAttribute` reference table.
8. **Any Microsoft statement that AppContainer apps cannot show arbitrary UI or lack Win32k.** Not found.
9. **PyInstaller / frozen Python at low integrity or in AppContainer** — no cpython issue; UNVERIFIED.
10. **gh-118486 / gh-118773 / gh-118488** — fetch blocked by GitHub API rate limit; only second-hand references.
11. **`JOBOBJECT_BASIC_UI_RESTRICTIONS` semantics** in detail — only the "a job with UI limits cannot be nested" rule was captured.

## SEARCH-INFRA notes (for whoever repeats this)
- Microsoft Learn's own JSON search API is far more reliable than the configured engines: `https://learn.microsoft.com/api/search?search=<urlencoded>&locale=en-us&$top=20`.
- Default engine `ddg-lite` fails with HTTP 403; `bing` via `advanced_search` returns geo-localized RU results (useless for English MS docs).
- GitHub's REST search API (`https://api.github.com/search/issues?q=repo%3Apython%2Fcpython+<terms>`) is the right way to mine cpython; unauthenticated rate limit is ~10 req/min and was hit.
- 404 URL list (do not retry): `/win32/api/jobapi2/nf-jobapi2-createjobobject`, `/win32/api/jobapi2/nf-jobapi2-isprocessinjob`, `/win32/api/winnt/ne-winnt-jobobjectinfoclass`, `/win32/api/winnt/nf-winbase-createjobobjectw`, `/win32/api/winnt/ne-winnt-token_child_process_flags`, `/win32/api/userenv/nf-userenv-isprocessinisolatedcontainer`, `/win32/api/userenv/nf-userenv-createappcontainertoken`.
