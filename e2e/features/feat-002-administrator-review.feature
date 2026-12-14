Feature: FEAT-002 Administrator Review

  @FEAT-002 @FAC-001
  Scenario: Review pending requests from both employees
    Given Morgan Example is signed in as the designated administrator
    And Riley Example has Pending Annual leave from July 12 through July 14, 2027 with the note "Family visit"
    And Casey Example has Pending Personal leave for July 12, 2027 without a note
    And Riley also has Approved, Declined and Withdrawn leave on file
    When Morgan opens the Pending queue
    Then only Riley's Pending Annual request and Casey's Pending Personal request are listed
    When Morgan opens Riley's Annual request from the queue
    Then the details show Riley Example, Annual leave, the inclusive dates July 12 through July 14, 2027 and the saved note "Family visit"
    When Morgan returns to the queue and opens Casey's Personal request
    Then the details show Casey Example, Personal leave for July 12, 2027 and "No note provided."

  @FEAT-002 @FAC-001
  Scenario: Show an empty queue when no leave is pending
    Given Morgan Example is signed in as the designated administrator
    And the only saved leave requests are Approved, Declined or Withdrawn
    When Morgan opens the Pending queue
    Then it shows "No pending requests" and lists no requests

  @FEAT-002 @FAC-002
  Scenario: Warn about a shared boundary with pending leave without blocking approval
    Given Morgan Example is signed in as the designated administrator
    And Riley Example has Pending Annual leave from July 12 through July 14, 2027
    And Riley has separate Pending Personal leave from July 14 through July 16, 2027
    When Morgan opens Riley's Annual request for review
    Then the Overlapping leave advisory lists only the Pending Personal leave from July 14 through July 16, 2027
    When Morgan confirms approval of the Annual request despite the advisory
    Then the Annual request shows Approved
    And the separate Personal request remains Pending in the queue

  @FEAT-002 @FAC-002
  Scenario: Warn about a shared boundary with approved leave
    Given Morgan Example is signed in as the designated administrator
    And Riley Example has Pending Annual leave from July 12 through July 14, 2027
    And Riley has Approved Personal leave from July 10 through July 12, 2027
    When Morgan opens Riley's Annual request for review
    Then the Overlapping leave advisory lists only the Approved Personal leave from July 10 through July 12, 2027
    And Morgan can still choose to approve or decline the Annual request

  @FEAT-002 @FAC-002
  Scenario: Warn about a shared boundary with migrated approved leave
    Given Morgan Example is signed in as the designated administrator
    And Riley Example has Pending Annual leave from July 12 through July 14, 2027
    And Riley has Approved Personal leave carried forward from the previous tracker from July 14 through July 15, 2027
    When Morgan opens Riley's Annual request for review
    Then the Overlapping leave advisory lists only the Approved Personal leave from July 14 through July 15, 2027
    And Morgan can still choose to approve or decline the Annual request

  @FEAT-002 @FAC-003
  Scenario: Ignore leave for a different employee on a shared date
    Given Morgan Example is signed in as the designated administrator
    And Riley Example has Pending Annual leave from July 12 through July 14, 2027
    And the only other request is Casey Example's Pending Personal leave for July 12, 2027
    When Morgan opens Riley's Annual request for review
    Then no Overlapping leave advisory is shown

  @FEAT-002 @FAC-003
  Scenario: Ignore declined leave on the same dates
    Given Morgan Example is signed in as the designated administrator
    And Riley Example has Pending Annual leave from July 12 through July 14, 2027
    And the only other request is Riley's Declined Personal leave for those same dates
    When Morgan opens Riley's Annual request for review
    Then no Overlapping leave advisory is shown

  @FEAT-002 @FAC-003
  Scenario: Ignore withdrawn leave on the same dates
    Given Morgan Example is signed in as the designated administrator
    And Riley Example has Pending Annual leave from July 12 through July 14, 2027
    And the only other request is Riley's Withdrawn Personal leave for those same dates
    When Morgan opens Riley's Annual request for review
    Then no Overlapping leave advisory is shown

  @FEAT-002 @FAC-003
  Scenario: Ignore approved leave with no shared date
    Given Morgan Example is signed in as the designated administrator
    And Riley Example has Pending Annual leave from July 12 through July 14, 2027
    And the only other request is Riley's Approved Personal leave from July 15 through July 16, 2027
    When Morgan opens Riley's Annual request for review
    Then no Overlapping leave advisory is shown

  @FEAT-002 @FAC-003
  Scenario: Do not count a request as overlapping itself
    Given Morgan Example is signed in as the designated administrator
    And the only request is Riley Example's Pending Annual leave from July 12 through July 14, 2027
    When Morgan opens Riley's Annual request for review
    Then no Overlapping leave advisory is shown

  @FEAT-002 @FAC-004
  Scenario: Cancel a decision and leave the request pending
    Given Morgan Example is reviewing Riley Example's Pending Annual leave from July 12 through July 14, 2027
    When Morgan chooses to approve the request and then cancels the confirmation
    Then the review still shows Pending and Morgan can choose a decision again
    And Riley's Annual request remains in the Pending queue

  @FEAT-002 @FAC-004
  Scenario: Save an approval and show it to the employee
    Given Morgan Example is reviewing Riley Example's Pending Annual leave from July 12 through July 14, 2027
    And Casey Example also has Pending Personal leave for July 12, 2027
    When Morgan confirms approval of Riley's request
    Then the review confirms the saved approval and shows Approved
    And the Pending queue lists Casey's Personal request but no longer lists Riley's Annual request
    When Riley signs in and reopens the Annual request from My requests
    Then its details show Approved

  @FEAT-002 @FAC-004
  Scenario: Save a decline and show it to the employee
    Given Morgan Example is reviewing Casey Example's Pending Personal leave for July 12, 2027
    And Riley Example also has Pending Annual leave from July 12 through July 14, 2027
    When Morgan confirms decline of Casey's request
    Then the review confirms the saved decline and shows Declined
    And the Pending queue lists Riley's Annual request but no longer lists Casey's Personal request
    When Casey signs in and reopens the Personal request from My requests
    Then its details show Declined

  @FEAT-002 @FAC-005
  Scenario: Keep a withdrawal when an open review attempts a decision
    Given Morgan Example opened the review of Riley Example's Pending Annual leave from July 12 through July 14, 2027
    And Riley confirms withdrawal of that request in a separate session while Morgan's review remains open
    When Morgan attempts to confirm approval from the open review
    Then Morgan is told that the decision was not recorded and the latest status is Withdrawn
    And the refreshed review shows Withdrawn with neither an approve nor a decline option
    And the request is absent from the Pending queue after Morgan returns to it
