Feature: FEAT-000 Portal Foundation

  @FEAT-000 @FAC-001
  Scenario: Report that the portal service is healthy
    Given the portal service is running
    When a client sends a GET request to /api/health
    Then the service responds with HTTP 200 and a JSON body
    And the response reports the service status as "ok"

  @FEAT-000 @FAC-002
  Scenario: Provision a new employee and complete first sign-in
    Given Morgan Example is signed in as an administrator on Employee accounts
    And Riley Example does not yet have a portal account
    When Morgan creates an employee account using Riley's display name and assigned employee identifier
    Then Morgan sees confirmation that Riley's account was created
    And Morgan receives a newly generated setup link for private delivery to Riley
    When Riley opens the privately delivered link and sets a first password
    And Riley signs in with the assigned employee identifier and the new password
    Then Riley lands on My requests

  @FEAT-000 @FAC-003
  Scenario: Recover access with a replacement setup link
    Given Morgan Example is signed in as an administrator on Employee accounts
    And Casey Example has an enabled employee account with an existing password
    When Morgan confirms the password reset for Casey
    Then Morgan receives a newly generated replacement setup link for private delivery to Casey
    When Casey opens the privately delivered replacement link and sets a replacement password
    And Casey signs in with the assigned employee identifier and the replacement password
    Then Casey lands on My requests

  @FEAT-000 @FAC-004
  Scenario: Confirm that an employee account was disabled
    Given Morgan Example is signed in as an administrator on Employee accounts
    And Jordan Example has an enabled employee account
    When Morgan confirms that Jordan's account should be disabled
    Then Morgan sees confirmation that Jordan's account was disabled
    And Jordan's account is shown as Disabled

  @FEAT-000 @FAC-004
  Scenario: Return to credential sign-in after signing out
    Given Morgan Example is signed in as an administrator
    When Morgan signs out
    Then the portal returns to the credential sign-in screen
    And the screen offers fields for the account identifier and password

  @FEAT-000 @FAC-005
  Scenario: Navigate the administrator shell and switch themes
    Given Morgan Example is on the credential sign-in screen with the light theme selected
    When Morgan signs in as an administrator
    Then Morgan lands on Pending queue
    When Morgan switches to the dark theme in the administrator shell
    Then the administrator shell uses the dark theme
    When Morgan switches back to the light theme
    Then the administrator shell uses the light theme
    When Morgan opens Employee accounts from the administrator navigation
    Then the Employee accounts page is displayed
