Feature: FEAT-003 Tracker Cutover

  @FEAT-003 @FAC-001
  Scenario: Preview and import only the leave eligible at cutover
    Given the cutover business date is July 12, 2027 and the portal has no leave requests
    And the tracker export contains Pending leave both before and after cutover, Approved leave ending before, on and after cutover, and Declined and Withdrawn leave
    And the operator has verified the employee, leave type and status mappings
    When the operator previews the tracker export
    Then the preview reports four eligible and three excluded rows, with no errors or insertions
    And the eligible rows are both Pending requests, the Approved leave already underway that ends on cutover, and the future Approved leave
    And the employee histories and Pending queue remain empty
    When the operator imports the same export
    Then the import reports the same eligibility and exclusion counts and inserts exactly four requests
    And the employee histories show only the eligible leave for the correct employees with the mapped leave types, original dates and statuses

  @FEAT-003 @FAC-002
  Scenario: Reject a batch containing unresolved mappings, malformed leave and a duplicate key
    Given the operator has an export with a valid Pending row, ambiguous employee ownership, an unmapped leave type, an invalid date on eligible leave and a reused tracker key
    And the ambiguous employee has no verified mapping
    When the operator previews the export and then attempts to import it
    Then both reports identify the unresolved employee and leave type, the invalid date and the duplicate key
    And neither operation inserts a request
    And the valid Pending row is absent from the employee histories and Pending queue

  @FEAT-003 @FAC-003
  Scenario: Preserve portal decisions and withdrawals on an identical rerun
    Given the operator has imported the tracker export
    And the administrator has approved Riley's imported Pending Annual leave and Casey has withdrawn their imported Pending Personal leave in the portal
    When the operator imports the unchanged tracker export again
    Then the report counts all four eligible rows as already imported and inserts nothing
    And the original requests still show the portal approval and withdrawal without duplicates

  @FEAT-003 @FAC-003
  Scenario: Reject changed source data for an already imported key
    Given the operator has imported the tracker export and the administrator has approved Riley's imported Pending Annual leave
    And a revised export changes the dates of that same tracker request and includes a separate new Pending request
    When the operator attempts to import the revised export
    Then the report identifies the changed source data as a conflict and inserts nothing
    And Riley's original dates and portal approval are unchanged and the new request is absent

  @FEAT-003 @FAC-004
  Scenario: Review carried-forward leave and decide a Pending request without resubmission
    Given the operator has imported Riley's Pending Annual leave from July 8 through July 10, 2027 and Approved Personal leave from July 10 through July 12, 2027
    When Riley opens their request history
    Then the Approved Personal leave appears and its detail identifies it as carried forward
    When the administrator opens Riley's Pending Annual leave from the Pending queue
    Then the review shows the carried-forward Approved Personal leave as an advisory because the requests share July 10
    When the administrator confirms approval despite the advisory
    Then the same Annual request becomes Approved and leaves the Pending queue without Riley resubmitting it
    And Riley sees the approval on the original request in their history
