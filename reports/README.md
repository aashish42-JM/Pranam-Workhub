# Reports and metric definitions

The Reports page applies optional date filters consistently:

- Task reports include tasks whose **deadline** is within the selected range.
- Attendance and work-hour reports use attendance-record dates.
- Leave reports include requests whose start/end interval overlaps the selected
  range. Approved leave days are inclusive calendar days, clipped to that range.
- Client filters apply to task reports. Admin employee filters apply to task,
  attendance, and leave reports. Employee reports are always scoped to the
  signed-in employee, regardless of query parameters.

Task status groups are mutually exclusive: Completed is Approved or Completed;
Pending Work is Assigned, In Progress, or Revision Requested; Awaiting Approval
is Submitted for Review or Under Review. Overdue tasks are an additional,
overlapping count of unfinished tasks with a deadline before today.

The on-time rate is calculated from tasks currently in a completed status that
have a `TaskStatusHistory` Completed transition. The first recorded completion
date is compared with the task deadline using the configured local timezone;
completion on the deadline date counts as on time. Completed tasks without an
audit timestamp are excluded from both numerator and denominator.

Work hours sum only attendance records with both check-in and check-out
timestamps. Incomplete shifts are counted separately and excluded from hours.
Absence totals include only admin-finalized absence records. Charts show raw
counts/hours and do not assign productivity scores.
