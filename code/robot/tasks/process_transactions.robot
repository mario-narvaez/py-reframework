*** Settings ***
Documentation    Download a demo statement for each valid row in the input CSV.
Library          Collections
Library          py_reframework.transactions
Library          py_reframework.portal_support
Resource         ../resources/demo_portal.resource
Task Teardown    Finish Batch

*** Variables ***
${CONFIG_FILE}        ${CURDIR}${/}..${/}..${/}..${/}process${/}config.csv
${RUN_DIR}            ${None}
${HEADLESS}           ${False}
${BROWSER_OPEN}       ${False}
${RUN_STATE}          ${None}
${OUTAGE_THRESHOLD}   ${3}

*** Tasks ***
Process Statement Transactions
    ${state}=    Create Dictionary
    ...    session_ready=${False}
    ...    successes=${0}
    ...    business_failures=${0}
    ...    system_failures=${0}
    ...    consecutive_failures=${0}
    Set Test Variable    ${RUN_STATE}    ${state}
    ${batch}=    Initialize Batch    ${CONFIG_FILE}    ${RUN_DIR}
    Log    Results CSV: ${batch}[results_path]    console=${True}
    Initialize Portal Session    ${batch}    ${state}
    FOR    ${transaction}    IN    @{batch}[transactions]
        Process Transaction With Recovery    ${batch}    ${transaction}    ${state}
        Stop If Too Many System Failures    ${state}
    END
    Fail If Batch Has Failures    ${state}

*** Keywords ***
Begin Transaction Suite
    [Arguments]    ${batch}
    ${state}=    Create Dictionary
    ...    session_ready=${False}
    ...    successes=${0}
    ...    business_failures=${0}
    ...    system_failures=${0}
    ...    consecutive_failures=${0}
    ...    skipped=${0}
    ...    stop_reason=${EMPTY}
    ...    initialization_failed=${False}
    Set Suite Variable    ${RUN_STATE}    ${state}
    Set Suite Variable    ${BATCH}    ${batch}
    Log    Results CSV: ${batch}[results_path]    console=${True}
    TRY
        Initialize Portal Session    ${batch}    ${state}
    EXCEPT    AS    ${error}
        IF    ${BROWSER_OPEN}
            Capture Failure Evidence
        ELSE
            Log    No browser screenshot is available for the initialization failure.    WARN
        END
        Set To Dictionary    ${batch}    initialization_failed=${True}
        Set To Dictionary    ${state}    stop_reason=Initialization failed: ${error}    initialization_failed=${True}
        Log    Initialization failed: ${error}    WARN    console=${True}
    END

Process One Transaction
    [Arguments]    ${index}
    ${transaction}=    Get From List    ${BATCH}[transactions]    ${index}
    IF    $RUN_STATE["stop_reason"]
        Record Transaction Result    ${BATCH}    ${transaction}    skipped
        ...    error=${RUN_STATE}[stop_reason]    attempts=${0}
        ${count}=    Evaluate    $RUN_STATE["skipped"] + 1
        Set To Dictionary    ${RUN_STATE}    skipped=${count}
        Skip    ${RUN_STATE}[stop_reason]
    END
    ${previous_business}=    Set Variable    ${RUN_STATE}[business_failures]
    ${previous_system}=    Set Variable    ${RUN_STATE}[system_failures]
    TRY
        Process Transaction With Recovery    ${BATCH}    ${transaction}    ${RUN_STATE}
    EXCEPT    AS    ${error}
        Set To Dictionary    ${RUN_STATE}    stop_reason=Run stopped after a non-retryable failure: ${error}
        Fail    ${error}
    END
    IF    ${RUN_STATE}[consecutive_failures] >= ${OUTAGE_THRESHOLD}
        Set To Dictionary    ${RUN_STATE}    stop_reason=Stopped after ${OUTAGE_THRESHOLD} consecutive system failures.
        Log    ${RUN_STATE}[stop_reason]    console=${True}
    END
    IF    ${RUN_STATE}[business_failures] > ${previous_business}
        IF    $transaction["error"]
            Log    No relevant browser screenshot is available for input validation.    WARN
        END
        Fail    Business failure; see results CSV.
    END
    IF    ${RUN_STATE}[system_failures] > ${previous_system}
        Fail    System failure; see results CSV.
    END

Finish Transaction Suite
    Record Run Outcome    ${BATCH}    ${RUN_STATE}
    Log    Summary: ${RUN_STATE}[successes] succeeded, ${RUN_STATE}[business_failures] business failures, ${RUN_STATE}[system_failures] system failures, ${RUN_STATE}[skipped] skipped.    console=${True}
    IF    ${BROWSER_OPEN}
        Close Browser    ALL
        Set Suite Variable    ${BROWSER_OPEN}    ${False}
    END
    IF    ${RUN_STATE}[initialization_failed]
        Fail    ${RUN_STATE}[stop_reason]
    END

Process Transaction With Recovery
    [Arguments]    ${batch}    ${transaction}    ${state}
    IF    $transaction["error"]
        Record Transaction Result    ${batch}    ${transaction}    business_failure
        ...    error=${transaction}[error]    attempts=${0}
        ${count}=    Evaluate    $state["business_failures"] + 1
        Set To Dictionary    ${state}    business_failures=${count}
        RETURN
    END
    ${maximum_attempts}=    Evaluate    $batch["max_retries"] + 1
    FOR    ${index}    IN RANGE    ${maximum_attempts}
        ${attempt}=    Evaluate    $index + 1
        TRY
            ${result}=    Process Statement Attempt    ${batch}    ${transaction}    ${state}
            IF    $result["status"] == "retryable"
                IF    ${attempt} < ${maximum_attempts}
                    Log    Portal returned HTTP ${result}[http_status]; retrying after ${batch}[retry_delay_seconds] seconds.    console=${True}
                    Sleep    ${batch}[retry_delay_seconds] seconds
                    CONTINUE
                END
                Set To Dictionary    ${result}    status=system_failure
            END
        EXCEPT
            IF    ${BROWSER_OPEN}
                Capture Failure Evidence
            ELSE
                Log    No browser screenshot is available for this failure.    WARN
            END
            ${result}=    Create Dictionary
            ...    status=system_failure
            ...    download_path=${EMPTY}
            ...    error=Non-retryable system failure; see Robot log.
            Record Transaction Outcome    ${batch}    ${transaction}    ${state}    ${result}    ${attempt}
            Fail    Non-retryable system failure; see Robot log and results CSV.
        END
        Record Transaction Outcome    ${batch}    ${transaction}    ${state}    ${result}    ${attempt}
        RETURN
    END

Process Statement Attempt
    [Arguments]    ${batch}    ${transaction}    ${state}
    ${temporary_status}=    Ensure Portal Session    ${batch}    ${state}
    IF    $temporary_status is not None
        ${result}=    Create Dictionary
        ...    status=retryable
        ...    http_status=${temporary_status}
        ...    download_path=${EMPTY}
        ...    error=Portal returned temporary HTTP ${temporary_status}; retries exhausted.
        RETURN    ${result}
    END
    ${applied}=    Apply Demo Date Range    ${transaction}[start_date]    ${transaction}[end_date]
    IF    not ${applied}
        ${result}=    Create Dictionary
        ...    status=business_failure
        ...    download_path=${EMPTY}
        ...    error=Apply Range was disabled because a date was missing.
        RETURN    ${result}
    END
    ${download_path}=    Reserve Batch Statement Path    ${batch}
    ${path}=    Download Demo Statement
    ...    ${download_path}
    ...    ${batch}[download_timeout_seconds]
    ${valid}=    Check Demo Statement    ${path}    ${transaction}[start_date]    ${transaction}[end_date]
    IF    not ${valid}
        Capture Failure Evidence
        Close Portal Session
        Set To Dictionary    ${state}    session_ready=${False}
        ${result}=    Create Dictionary
        ...    status=system_failure
        ...    download_path=${EMPTY}
        ...    error=Downloaded statement does not contain the requested date range.
        RETURN    ${result}
    END
    ${result}=    Create Dictionary    status=success    download_path=${path}    error=${EMPTY}
    RETURN    ${result}

Initialize Portal Session
    [Arguments]    ${batch}    ${state}
    ${maximum_attempts}=    Evaluate    $batch["max_retries"] + 1
    FOR    ${index}    IN RANGE    ${maximum_attempts}
        ${temporary_status}=    Ensure Portal Session    ${batch}    ${state}
        IF    $temporary_status is None
            RETURN
        END
        IF    ${index} + 1 < ${maximum_attempts}
            Log    Portal returned HTTP ${temporary_status}; retrying after ${batch}[retry_delay_seconds] seconds.    console=${True}
            Sleep    ${batch}[retry_delay_seconds] seconds
        END
    END
    Fail    Initialization failed: portal returned temporary HTTP ${temporary_status}; retries exhausted.

Ensure Portal Session
    [Arguments]    ${batch}    ${state}
    IF    $state["session_ready"]
        RETURN    ${None}
    END
    Load Portal Credentials
    ${http_status}=    Open Demo Portal    ${batch}[portal_url]    ${batch}[demo_delay_seconds]
    IF    $http_status in (502, 503, 504)
        Capture Failure Evidence
        Close Portal Session
        RETURN    ${http_status}
    END
    IF    ${http_status} < 200 or ${http_status} >= 400
        Fail    Portal returned non-retryable HTTP status ${http_status}.
    END
    Log In To Demo Portal
    Open Banking Page
    Set To Dictionary    ${state}    session_ready=${True}
    RETURN    ${None}

Record Transaction Outcome
    [Arguments]    ${batch}    ${transaction}    ${state}    ${result}    ${attempt}
    Record Transaction Result    ${batch}    ${transaction}    ${result}[status]
    ...    download_path=${result}[download_path]    error=${result}[error]    attempts=${attempt}
    IF    $result["status"] == "success"
        ${count}=    Evaluate    $state["successes"] + 1
        Set To Dictionary    ${state}    successes=${count}    consecutive_failures=${0}
    ELSE IF    $result["status"] == "business_failure"
        ${count}=    Evaluate    $state["business_failures"] + 1
        Set To Dictionary    ${state}    business_failures=${count}
    ELSE
        ${count}=    Evaluate    $state["system_failures"] + 1
        ${consecutive}=    Evaluate    $state["consecutive_failures"] + 1
        Set To Dictionary    ${state}    system_failures=${count}    consecutive_failures=${consecutive}
    END

Stop If Too Many System Failures
    [Arguments]    ${state}
    IF    ${state}[consecutive_failures] >= ${OUTAGE_THRESHOLD}
        Fail    Stopped after ${state}[consecutive_failures] consecutive system failures; see results CSV.
    END

Fail If Batch Has Failures
    [Arguments]    ${state}
    IF    ${state}[business_failures] > 0 or ${state}[system_failures] > 0
        Fail    One or more transactions failed; see results CSV.
    END

Close Portal Session
    Close Browser    ALL
    Set Suite Variable    ${BROWSER_OPEN}    ${False}

Finish Batch
    IF    $RUN_STATE is not None
        Log    Summary: ${RUN_STATE}[successes] succeeded, ${RUN_STATE}[business_failures] business failures, ${RUN_STATE}[system_failures] system failures.    console=${True}
    ELSE
        Log    Summary unavailable: batch state was not initialized.    WARN    console=${True}
    END
    Finish Browser Session
