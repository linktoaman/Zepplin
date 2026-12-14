Feature: FEAT-001 Employee Leave Requests

  @FEAT-001 @FAC-001
  Scenario: Submit a single day of leave without a note
    Given Riley Example is signed in and has no leave requests
    And Annual and Personal leave are available
    When Riley applies for Annual leave for February 8, 2027 with no note
    Then My requests shows a new Pending Annual request for February 8, 2027
    When Riley opens the new request from My requests
    Then the request details show that no note was provided

  @FEAT-001 @FAC-001
  Scenario: Submit an inclusive range of leave with a note
    Given Riley Example is signed in and has no leave requests
    And Annual and Personal leave are available
    When Riley applies for Personal leave from March 15 through March 17, 2027 with the note "Family visit"
    Then My requests shows one new Pending Personal request covering March 15 through March 17, 2027
    When Riley reopens the new request from My requests
    Then the request details show the full date range and the saved note "Family visit"

  @FEAT-001 @FAC-002
  Scenario: Leave type is required
    Given Riley Example is signed in and has no leave requests
    When Riley submits a request for April 12 through April 14, 2027 with the note "Travel plans" but leaves Leave type blank
    Then Leave type is highlighted with a message to select a leave type
    And the form retains both dates and the note
    And My requests still has no requests

  @FEAT-001 @FAC-002
  Scenario: Start date is required
    Given Riley Example is signed in and has no leave requests
    When Riley submits an Annual leave request with an end date of April 14, 2027 and the note "Travel plans" but leaves Start date blank
    Then Start date is highlighted with a message to enter a start date
    And the form retains Annual leave, the end date and the note
    And My requests still has no requests

  @FEAT-001 @FAC-002
  Scenario: End date is required
    Given Riley Example is signed in and has no leave requests
    When Riley submits an Annual leave request with a start date of April 12, 2027 and the note "Travel plans" but leaves End date blank
    Then End date is highlighted with a message to enter an end date
    And the form retains Annual leave, the start date and the note
    And My requests still has no requests

  @FEAT-001 @FAC-002
  Scenario: End date cannot precede start date
    Given Riley Example is signed in and has no leave requests
    When Riley submits an Annual leave request starting April 14, 2027 and ending April 12, 2027 with the note "Travel plans"
    Then End date is highlighted with a message that it must be on or after the start date
    And the form retains Annual leave, both entered dates and the note
    And My requests still has no requests

  @FEAT-001 @FAC-003
  Scenario: See the saved status of each request in history and details
    Given Riley Example is signed in and has the following saved leave requests:
      | Leave type | Start date | End date   | Status    |
      | Annual     | 2027-05-03 | 2027-05-03 | Pending   |
      | Personal   | 2027-05-10 | 2027-05-12 | Approved  |
      | Annual     | 2027-05-17 | 2027-05-18 | Declined  |
      | Personal   | 2027-05-24 | 2027-05-24 | Withdrawn |
    When Riley opens My requests
    Then each request shows its saved status alongside its leave type and dates
    When Riley opens each request's details from My requests
    Then each detail view shows the same status as its history entry
    When Riley returns to My requests and reopens both decided requests
    Then the Personal request for May 10 through May 12 still shows Approved
    And the Annual request for May 17 through May 18 still shows Declined

  @FEAT-001 @FAC-004
  Scenario: Cancel a withdrawal and keep the request Pending
    Given Casey Example is viewing a Pending Annual request for June 7 through June 9, 2027
    When Casey chooses to withdraw the request and then cancels the confirmation
    Then the request details still show Pending and withdrawal is still available
    And the request is still Pending in My requests

  @FEAT-001 @FAC-004
  Scenario: Withdraw a request and submit a separate corrected application
    Given Casey Example is viewing a Pending Annual request for June 7 through June 9, 2027 with the note "Summer break"
    When Casey confirms the withdrawal
    Then the original request shows Withdrawn with the same leave type, dates and note
    And it remains in My requests but is removed from the set of requests awaiting review
    When Casey applies for Annual leave from June 8 through June 9, 2027 with the note "Summer break"
    Then My requests shows a separate Pending request for the corrected dates
    And the original request still shows Withdrawn with its original details

  @FEAT-001 @FAC-005
  Scenario: A saved decision takes precedence over an open withdrawal confirmation
    Given Casey Example opens the withdrawal confirmation for a Pending Personal request for July 12, 2027
    And an Approved decision is saved while Casey still sees the withdrawal confirmation
    When Casey confirms the withdrawal from that view
    Then the portal reports that the withdrawal did not go through
    And the refreshed request details show Approved instead of Withdrawn
    And the refreshed details no longer offer withdrawal
