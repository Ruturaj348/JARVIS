/* ============================================================================
   J.A.R.V.I.S. COMBAT MODE — js/scenarios.js
   Demonstration task data. PURE DATA + VALIDATION. Nothing here executes a
   real action; the demo runner in app.js merely animates these definitions.

   Scenario schema:
   {
     id:             string  - unique key
     label:          string  - short button label
     command:        string  - example command text shown in the input
     title:          string  - task title shown in the task panel
     intro:          string  - status message shown while ANALYZING
     steps: [{ id, label, detail, ms }]  - ordered execution stages
     confirmAfterStep: number|null - 0-based index; raises AWAITING_INPUT
                                     after that step completes
     confirm: { requestId, title, message, consequence, optionLabel }
     failAtStep:     number|null - 0-based index of the step that fails
     failure: { code, message, recoverable }
   }
   Exposes: window.CombatScenarios { SCENARIOS, order, get, validate }
   ========================================================================== */
(function (global) {
  'use strict';

  var SCENARIOS = {

    /* ---------------------------------------------------------------- */
    standard: {
      id: 'standard',
      label: 'STANDARD',
      command: 'run level-two combat diagnostics',
      title: 'Level-Two Combat Diagnostics',
      intro: 'Running a level-two diagnostic across primary combat systems.',
      steps: [
        {
          id: 's1', label: 'Establish diagnostic link', ms: 1900,
          detail: 'Opening a read-only diagnostic channel to the suit telemetry bus.'
        },
        {
          id: 's2', label: 'Baseline sensor sweep', ms: 2300,
          detail: 'Sweeping environmental and structural sensors for calibration drift.'
        },
        {
          id: 's3', label: 'Recalibrate targeting array', ms: 2600,
          detail: 'Re-aligning targeting gyros against the factory reference profile.'
        },
        {
          id: 's4', label: 'Compile diagnostic report', ms: 1700,
          detail: 'Summarising results and writing the local session log.'
        }
      ],
      confirmAfterStep: null,
      confirm: null,
      failAtStep: null,
      failure: null,
      summary: 'Diagnostics complete. All primary combat systems within nominal range. Report stored in the local session log.'
    },

    /* ---------------------------------------------------------------- */
    approval: {
      id: 'approval',
      label: 'APPROVAL',
      command: 'overwrite targeting calibration file',
      title: 'Overwrite Targeting Calibration File',
      intro: 'A consequential file operation requires your approval mid-task.',
      steps: [
        {
          id: 's1', label: 'Locate calibration profile', ms: 1600,
          detail: 'Searching for the MARK-42 targeting profile in the local vault.'
        },
        {
          id: 's2', label: 'Generate new calibration', ms: 2200,
          detail: 'Deriving a candidate profile from the latest range-test data.'
        },
        {
          id: 's3', label: 'Write calibration file', ms: 2100,
          detail: 'Replacing the existing profile on disk (authorised by user).'
        },
        {
          id: 's4', label: 'Verify written profile', ms: 1700,
          detail: 'Re-reading the file and validating its checksum.'
        }
      ],
      confirmAfterStep: 1, // decision is raised after steps[1] completes
      confirm: {
        requestId: 'req-overwrite-1',
        title: 'Approve file overwrite',
        message: 'Writing the new profile will replace "MARK42_targeting.cal" in the suit vault. The previous calibration will be archived, not deleted.',
        consequence: 'FILE OPERATION - RESTRICTED ACTION',
        optionLabel: 'overwrite'
      },
      failAtStep: null,
      failure: null,
      summary: 'Calibration file replaced and verified. Targeting array is using the MARK-42 range-test profile.'
    },

    /* ---------------------------------------------------------------- */
    failure: {
      id: 'failure',
      label: 'FAILURE',
      command: 'resync targeting servos',
      title: 'Targeting Servo Resynchronisation',
      intro: 'Stage two will fail so the error and recovery flow can be reviewed.',
      steps: [
        {
          id: 's1', label: 'Power servo bus', ms: 1700,
          detail: 'Bringing the targeting servo bus online.'
        },
        {
          id: 's2', label: 'Handshake with servo controller', ms: 2400,
          detail: 'Requesting a response from the servo controller.'
        },
        {
          id: 's3', label: 'Re-sync encoder offsets', ms: 2100,
          detail: 'Zeroing encoder offsets across both gimbals.'
        }
      ],
      confirmAfterStep: null,
      confirm: null,
      failAtStep: 1,
      failure: {
        code: 'SERVO_TIMEOUT',
        message: 'Servo controller did not respond within the 4.0 s window. Check the servo bus and retry.',
        recoverable: true
      },
      summary: null
    },

    /* ---------------------------------------------------------------- */
    custom: {
      id: 'custom',
      label: 'CUSTOM',
      command: '',
      title: 'Custom Command',
      intro: 'Interpreting your request and planning a demonstration run.',
      steps: [
        {
          id: 's1', label: 'Parse request', ms: 1400,
          detail: 'Breaking the command into authorised, executable actions.'
        },
        {
          id: 's2', label: 'Plan execution', ms: 1800,
          detail: 'Ordering the actions and checking them against current permissions.'
        },
        {
          id: 's3', label: 'Execute plan', ms: 2600,
          detail: 'Running the planned actions in sequence (simulated).'
        },
        {
          id: 's4', label: 'Verify results', ms: 1500,
          detail: 'Confirming each action produced the expected result.'
        }
      ],
      confirmAfterStep: null,
      confirm: null,
      failAtStep: null,
      failure: null,
      summary: 'Demonstration run finished. In a live deployment the connected J.A.R.V.I.S. runtime would execute this command for real.'
    }
  };

  var ORDER = ['standard', 'approval', 'failure', 'custom'];

  /**
   * Validates every scenario. Returns an array of problem strings;
   * an empty array means all scenarios are internally consistent.
   */
  function validate() {
    var problems = [];
    var seenIds = {};

    ORDER.forEach(function (key) {
      var sc = SCENARIOS[key];
      if (!sc) { problems.push('ORDER references missing scenario "' + key + '"'); return; }
      if (sc.id !== key) { problems.push('Scenario key/id mismatch: ' + key); }
      if (seenIds[sc.id]) { problems.push('Duplicate scenario id: ' + sc.id); }
      seenIds[sc.id] = true;

      if (!sc.title) { problems.push(sc.id + ': missing title'); }
      if (!sc.steps || sc.steps.length < 2) { problems.push(sc.id + ': needs at least 2 steps'); }

      var stepIds = {};
      (sc.steps || []).forEach(function (s, i) {
        if (!s.id) { problems.push(sc.id + ': step ' + i + ' missing id'); }
        if (stepIds[s.id]) { problems.push(sc.id + ': duplicate step id "' + s.id + '"'); }
        stepIds[s.id] = true;
        if (typeof s.ms !== 'number' || s.ms < 200) { problems.push(sc.id + ': step "' + s.id + '" has invalid ms'); }
      });

      if (sc.confirmAfterStep !== null && sc.confirmAfterStep !== undefined) {
        if (typeof sc.confirmAfterStep !== 'number' ||
            sc.confirmAfterStep < 0 ||
            sc.confirmAfterStep >= (sc.steps ? sc.steps.length : 0)) {
          problems.push(sc.id + ': confirmAfterStep out of range');
        }
        if (!sc.confirm || !sc.confirm.requestId || !sc.confirm.title || !sc.confirm.message) {
          problems.push(sc.id + ': confirm block incomplete');
        }
      }

      if (sc.failAtStep !== null && sc.failAtStep !== undefined) {
        if (typeof sc.failAtStep !== 'number' ||
            sc.failAtStep < 0 ||
            sc.failAtStep >= (sc.steps ? sc.steps.length : 0)) {
          problems.push(sc.id + ': failAtStep out of range');
        }
        if (!sc.failure || !sc.failure.code || !sc.failure.message) {
          problems.push(sc.id + ': failure block incomplete');
        }
      }
    });

    return problems;
  }

  global.CombatScenarios = Object.freeze({
    SCENARIOS: SCENARIOS,
    order: Object.freeze(ORDER),
    get: function (id) { return SCENARIOS[id] || null; },
    validate: validate
  });

})(typeof window !== 'undefined' ? window : globalThis);
