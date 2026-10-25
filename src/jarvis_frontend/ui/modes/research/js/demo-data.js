/* ==========================================================================
   J.A.R.V.I.S. - Deep Research Mode UI
   demo-data.js - LOCAL DEMONSTRATION DATA ONLY.

   Every scenario in this file is illustrative sample content so the UI can
   be reviewed without a backend. Nothing here performs real web research,
   real verification, or real AI reasoning. All panels that render this data
   are labeled as demonstration content in the interface.

   Replace this module (or bypass it) via the integration layer - see
   INTEGRATION.md. A real JARVIS runtime should feed the same event shapes
   documented there instead of this data.
   ========================================================================== */
(function () {
  'use strict';

  /** Source channels (matches the reference layout list). */
  var CHANNELS = [
    { id: 'web',    label: 'Web Search' },
    { id: 'docs',   label: 'Documentation' },
    { id: 'news',   label: 'Latest News' },
    { id: 'forums', label: 'Technical Forums' },
    { id: 'repos',  label: 'Code Repositories' },
    { id: 'models', label: 'AI Models' }
  ];

  /* ----------------------------------------------------------------------
     Scenario: "llm" - full comparison flow with a blocking decision question.
     Demonstrates: sources streaming, verification updates, findings, a
     decision that changes the recommended option, options + confirmation,
     and a full report.
     ---------------------------------------------------------------------- */
  var llm = {
    id: 'llm',
    label: 'Compare local LLMs for a 4 GB RAM PC',
    query: 'Which local LLM should JARVIS run on an Intel i3 with 4 GB RAM?',
    hasQuestion: true,
    question: {
      id: 'q-weighting',
      text: 'For this hardware (Intel i3, 4 GB RAM, no GPU), how should I weight the comparison between answer quality and response speed?',
      allowFreeText: true,
      defaultChoiceId: 'balanced',
      choices: [
        { id: 'quality',  label: 'Answer quality first', detail: 'Favors 3B-class models. Slower responses are acceptable.' },
        { id: 'speed',    label: 'Response speed first', detail: 'Favors compact 0.5B-1.1B models that reply quickly.' },
        { id: 'balanced', label: 'Balanced', detail: 'Weigh quality and speed evenly.' }
      ],
      recommendMap: { quality: 'A', speed: 'B', balanced: 'A' },
      recommendReason: {
        quality:  'Weighted for answer quality, as you requested.',
        speed:    'Weighted for response speed, as you requested.',
        balanced: 'Weighted evenly between quality and speed, as you requested.'
      }
    },
    initialRecommendedId: 'A',
    optionsIntro: 'Three viable approaches emerged from the evidence. Select one to inspect details, then confirm your choice.',
    options: [
      {
        id: 'A',
        name: 'Quantized 3B-class model (Qwen2.5-3B, Q4, llama.cpp)',
        tag: 'Recommended',
        tagline: 'Best answer quality within the hardware budget',
        pros: [
          'Strongest reasoning and summarization quality of the three',
          'Runs fully offline once weights are downloaded',
          'Mature tooling: llama.cpp, Ollama and the GGUF ecosystem'
        ],
        cons: [
          'Needs roughly 2.4-3 GB RAM at Q4 - tight on a 4 GB machine',
          'Slow on a 2-core i3 (roughly 5-9 tokens/s, illustrative)',
          'Model download weighs about 1.8-2 GB'
        ],
        scores: { Quality: 9, Speed: 5, Cost: 7, Maintenance: 6 },
        evidence: 'Strong',
        tradeoff: 'Trades speed and memory headroom for noticeably better answers.'
      },
      {
        id: 'B',
        name: 'Compact model (Qwen2.5-0.5B or TinyLlama 1.1B)',
        tag: 'Good',
        tagline: 'Fastest responses and a lighter memory footprint',
        pros: [
          'Comfortably fits under 1.5 GB RAM',
          'Noticeably faster token rate on low-end CPUs',
          'Good enough for short, command-style answers'
        ],
        cons: [
          'Weaker multi-step reasoning and synthesis',
          'More prone to shallow or generic answers'
        ],
        scores: { Quality: 6, Speed: 9, Cost: 8, Maintenance: 7 },
        evidence: 'Moderate',
        tradeoff: 'Trades answer depth for speed and memory headroom.'
      },
      {
        id: 'C',
        name: 'No-LLM pipeline (retrieval + response templates)',
        tag: 'Alternative',
        tagline: 'Most predictable and easiest to maintain',
        pros: [
          'Tiny footprint (about 150 MB)',
          'Deterministic behavior that is trivial to debug',
          'No model downloads and no licensing questions'
        ],
        cons: [
          'Cannot synthesize new prose; templated replies only',
          'Answers feel rigid for open-ended questions'
        ],
        scores: { Quality: 4, Speed: 10, Cost: 9, Maintenance: 9 },
        evidence: 'Limited',
        tradeoff: 'Trades all generative ability for predictability and minimal resources.'
      }
    ],
    summary: {
      base: 'Based on the collected evidence, the quantized 3B-class model (Option A) provides the best balance of answer quality and offline capability for this machine. It is, however, close to the memory ceiling: expect tight headroom with the OS running. Option B is the pragmatic pick when instant responses matter more than depth, and Option C remains a solid fallback if the goal is a minimal, predictable system.',
      byChoice: {
        quality:  'You asked to prioritize answer quality, so Option A is recommended.',
        speed:    'You asked to prioritize response speed, so Option B moves to the top recommendation.',
        balanced: 'You chose a balanced weighting, which keeps Option A in front with Option B as a strong runner-up.'
      },
      advice: 'You can select an option above and confirm it, or ask a follow-up research question below.'
    },
    stages: [
      { id: 'st1', title: 'Understand the research question', weight: 10, statusLine: 'Analyzing the question.',
        tasks: [ { id: 't11', label: 'Parse intent and constraints' }, { id: 't12', label: 'Extract hardware limits (i3, 4 GB RAM)' }, { id: 't13', label: 'Define comparison criteria' } ] },
      { id: 'st2', title: 'Identify useful sources', weight: 15, statusLine: 'Identifying useful sources.',
        tasks: [ { id: 't21', label: 'Scan web results' }, { id: 't22', label: 'Check project documentation' }, { id: 't23', label: 'Shortlist forums and repositories' } ] },
      { id: 'st3', title: 'Collect evidence', weight: 25, statusLine: 'Gathering sources.',
        tasks: [ { id: 't31', label: 'Fetch primary sources' }, { id: 't32', label: 'Extract key claims' }, { id: 't33', label: 'Stage candidate evidence' } ] },
      { id: 'st4', title: 'Verify and cross-check claims', weight: 20, statusLine: 'Validating evidence.',
        tasks: [ { id: 't41', label: 'Corroborate RAM estimates' }, { id: 't42', label: 'Check publication recency' }, { id: 't43', label: 'Flag conflicting reports' } ] },
      { id: 'st5', title: 'Compare relevant findings', weight: 15, statusLine: 'Comparing findings.',
        tasks: [ { id: 't51', label: 'Score candidate options' }, { id: 't52', label: 'Weigh trade-offs' } ] },
      { id: 'st6', title: 'Prepare the final report', weight: 15, statusLine: 'Preparing the report.',
        tasks: [ { id: 't61', label: 'Assemble summary' }, { id: 't62', label: 'Attach references' } ] }
    ],
    sources: [
      { id: 's1', type: 'repos',  title: 'llama.cpp - quantization notes and memory discussion', domain: 'github.com/ggml-org/llama.cpp', url: 'https://github.com/ggml-org/llama.cpp', summary: 'Project documentation and issue threads discuss Q4 quantization memory tables for 3B-class models.', relevance: 92, verification: 'cross-checked', appearAt: 0 },
      { id: 's2', type: 'models', title: 'Qwen2.5 model family overview', domain: 'qwenlm.github.io', url: 'https://qwenlm.github.io/blog/qwen2.5/', summary: 'Official model cards list parameter sizes and intended use; the 3B instruct variant suits this budget.', relevance: 88, verification: 'verified', appearAt: 1 },
      { id: 's3', type: 'forums', title: 'r/LocalLLaMA - low-RAM inference experiences', domain: 'reddit.com/r/LocalLLaMA', url: 'https://www.reddit.com/r/LocalLLaMA/', summary: 'Community threads report hands-on results for 0.5B-3B models on constrained CPUs and RAM budgets.', relevance: 84, verification: 'pending', appearAt: 2, verifyTo: 'cross-checked' },
      { id: 's4', type: 'forums', title: 'Hacker News - local model speed discussions', domain: 'news.ycombinator.com', url: 'https://news.ycombinator.com/', summary: 'Threads compare token throughput of small models across CPU generations; estimates vary widely.', relevance: 71, verification: 'unverified', appearAt: 3 },
      { id: 's5', type: 'docs',   title: 'Ollama model library and RAM requirements', domain: 'ollama.com', url: 'https://ollama.com/library', summary: 'Per-model pages list RAM requirements consistent with community benchmarks for compact models.', relevance: 81, verification: 'verified', appearAt: 4 },
      { id: 's6', type: 'web',    title: 'TinyLlama 1.1B model card', domain: 'huggingface.co', url: 'https://huggingface.co/TinyLlama', summary: 'Model card describes the 1.1B parameter footprint and intended use cases.', relevance: 74, verification: 'cross-checked', appearAt: 5 },
      { id: 's7', type: 'docs',   title: 'ONNX Runtime documentation', domain: 'onnxruntime.ai', url: 'https://onnxruntime.ai/docs/', summary: 'Documentation covers CPU-optimized execution paths relevant to low-end hardware.', relevance: 63, verification: 'pending', appearAt: 6, verifyTo: 'cross-checked' },
      { id: 's8', type: 'news',   title: 'Local AI tooling release notes', domain: 'news.ycombinator.com', url: 'https://news.ycombinator.com/', summary: 'Recent release discussions mention improved quantization tooling for small models.', relevance: 58, verification: 'unverified', appearAt: 7 }
    ],
    findings: {
      key: [
        { text: 'Q4-quantized 3B-class models are generally reported to fit in roughly 2.4-3 GB of RAM - feasible but tight on a 4 GB Windows machine once the OS and shell reserve their share.', refs: ['s1', 's2'] },
        { text: 'Compact 0.5B-1.1B models respond several times faster on low-end CPUs but clearly trail 3B models on reasoning-heavy prompts.', refs: ['s4', 's6'] },
        { text: 'A template-based pipeline without any LLM removes the memory bottleneck entirely, at the cost of producing only templated replies.', refs: [] }
      ],
      supporting: [
        { text: 'The llama.cpp project documents per-quantization memory tables that are frequently cited by community benchmarks.', refs: ['s1'] },
        { text: 'Community reports describe usable Qwen2.5-3B Q4 experiences on 8 GB machines and marginal-but-possible setups on 4 GB with aggressive tuning.', refs: ['s3'] },
        { text: 'Ollama model pages list RAM requirements consistent with the estimates above.', refs: ['s5'] }
      ],
      conflicting: [
        { text: 'One blog post claims 3B models require at least 8 GB of RAM; maintainer threads in llama.cpp issues contradict this, showing Q4 3B running near 2.6 GB. Resolved toward the measured thread evidence, but flagged for review.', refs: ['s1', 's3'] },
        { text: 'Token-speed estimates vary by a factor of 2-3 between reports, likely due to different CPU generations being compared.', refs: ['s4'] }
      ],
      uncertainties: [
        { text: 'Whether Windows memory compression will be enabled at runtime, which changes the effective headroom.', refs: [] },
        { text: 'Actual token throughput on this specific i3 generation was not measured; estimates come from community reports only.', refs: ['s4'] }
      ],
      conclusions: [
        { text: 'A quantized 3B model is the best default when answer quality matters and some slowness is acceptable.', refs: ['s1', 's2'] },
        { text: 'If replies must feel instant, a 0.5B-1.1B model is the safer choice on this hardware.', refs: ['s4', 's6'] }
      ],
      open: [
        { text: 'Should JARVIS keep a hybrid setup: a compact model for commands, with the 3B model loaded on demand for research?', refs: [] },
        { text: 'Would a future GPU (DirectML path) change the ranking?', refs: [] }
      ]
    }
  };

  /* ----------------------------------------------------------------------
     Scenario: "memory" - report + findings, NO alternatives comparison.
     Demonstrates requirement: do not force a comparison table when there
     are no meaningful alternatives.
     ---------------------------------------------------------------------- */
  var memory = {
    id: 'memory',
    label: 'Reduce JARVIS memory usage',
    query: 'How can JARVIS reduce its runtime memory usage below 1 GB on my Windows PC?',
    hasQuestion: false,
    initialRecommendedId: null,
    optionsIntro: '',
    options: null,
    summary: {
      base: 'The shell footprint is dominated by the WebView2 runtime plus resident UI assets, so the largest wins come from trimming DOM weight and deferring heavy panels. Batch-loading assistant subsystems on demand keeps steady-state usage lower. Measuring first (Task Manager baseline plus the Performance API) prevents optimizing the wrong layer.',
      byChoice: {},
      advice: 'No ranked alternatives apply here - this is a single-track optimization question, so the report presents recommendations directly.'
    },
    stages: [
      { id: 'st1', title: 'Understand the research question', weight: 10, statusLine: 'Analyzing the question.',
        tasks: [ { id: 't11', label: 'Parse intent and constraints' }, { id: 't12', label: 'Define the 1 GB target scope' } ] },
      { id: 'st2', title: 'Identify useful sources', weight: 15, statusLine: 'Identifying useful sources.',
        tasks: [ { id: 't21', label: 'Scan web results' }, { id: 't22', label: 'Check platform documentation' } ] },
      { id: 'st3', title: 'Collect evidence', weight: 25, statusLine: 'Gathering sources.',
        tasks: [ { id: 't31', label: 'Fetch primary sources' }, { id: 't32', label: 'Extract key claims' } ] },
      { id: 'st4', title: 'Verify and cross-check claims', weight: 20, statusLine: 'Validating evidence.',
        tasks: [ { id: 't41', label: 'Corroborate footprint reports' }, { id: 't42', label: 'Flag conflicting guidance' } ] },
      { id: 'st5', title: 'Consolidate recommendations', weight: 15, statusLine: 'Comparing findings.',
        tasks: [ { id: 't51', label: 'Rank recommendations' }, { id: 't52', label: 'Bound expected impact' } ] },
      { id: 'st6', title: 'Prepare the final report', weight: 15, statusLine: 'Preparing the report.',
        tasks: [ { id: 't61', label: 'Assemble summary' }, { id: 't62', label: 'Attach references' } ] }
    ],
    sources: [
      { id: 'm1', type: 'docs',   title: 'Windows memory management documentation', domain: 'learn.microsoft.com', url: 'https://learn.microsoft.com/en-us/windows/win32/memory/memory-management', summary: 'Platform documentation describes memory compression and working-set behavior relevant to steady-state usage.', relevance: 86, verification: 'verified', appearAt: 0 },
      { id: 'm2', type: 'docs',   title: 'Performance API overview', domain: 'developer.mozilla.org', url: 'https://developer.mozilla.org/en-US/docs/Web/API/Performance', summary: 'Web performance APIs allow in-shell measurement of resource timing and memory hints.', relevance: 72, verification: 'cross-checked', appearAt: 1 },
      { id: 'm3', type: 'forums', title: 'Discussions on WebView2 memory footprints', domain: 'news.ycombinator.com', url: 'https://news.ycombinator.com/', summary: 'Threads report mixed experiences with WebView2 baseline memory across runtime versions.', relevance: 66, verification: 'pending', appearAt: 2 },
      { id: 'm4', type: 'repos',  title: 'WebView2 samples repository', domain: 'github.com/MicrosoftEdge', url: 'https://github.com/MicrosoftEdge/WebView2Samples', summary: 'Official samples demonstrate deferred loading and multi-window lifecycle patterns.', relevance: 77, verification: 'cross-checked', appearAt: 3 },
      { id: 'm5', type: 'web',    title: 'Placeholder web result (demo)', domain: 'example.org', url: 'https://example.org/', summary: 'Demonstration placeholder entry showing an unverified, low-relevance source.', relevance: 40, verification: 'unverified', appearAt: 4 }
    ],
    findings: {
      key: [
        { text: 'Most of the shell resident memory is typically the WebView2 runtime plus UI assets, so trimming DOM weight and deferring panels helps first.', refs: ['m1', 'm4'] },
        { text: 'Loading assistant subsystems (TTS, ASR, telemetry) on demand keeps steady-state usage lower than keeping them resident.', refs: ['m2'] }
      ],
      supporting: [
        { text: 'Official WebView2 samples show deferred panel loading and window lifecycle patterns that reduce resident sets.', refs: ['m4'] },
        { text: 'Platform documentation indicates memory compression usually reduces overall footprint at modest CPU cost.', refs: ['m1'] }
      ],
      conflicting: [
        { text: 'Some third-party guides recommend disabling memory compression to save CPU; platform documentation contradicts this for memory-constrained machines.', refs: ['m1', 'm3'] }
      ],
      uncertainties: [
        { text: 'The exact baseline depends on the installed WebView2 runtime version.', refs: ['m4'] }
      ],
      conclusions: [
        { text: 'Measure first with Task Manager plus the Performance API, then lazy-load heavy panels; a sub-1 GB steady state is realistic for the shell alone.', refs: ['m1', 'm2'] }
      ],
      open: [
        { text: 'Should the research panel run in a separate WebView2 instance with its own lifecycle?', refs: [] }
      ]
    }
  };

  /* ----------------------------------------------------------------------
     Scenario: "generic" - runs for any free-typed question.
     Produces explicitly-labeled placeholder content (also exercises the
     "source without a link" state).
     ---------------------------------------------------------------------- */
  var generic = {
    id: 'generic',
    label: 'Ask something else (demo pipeline)',
    query: '',
    hasQuestion: false,
    initialRecommendedId: null,
    optionsIntro: '',
    options: null,
    summary: {
      base: 'Demonstration summary. The standalone prototype always produces this fixed pipeline result for free-typed questions so every interface state can be reviewed without a backend. When connected to the real JARVIS research runtime, this panel will present the actual analysis summary.',
      byChoice: {},
      advice: 'This is placeholder content from the demo pipeline - connect the integration layer to see real analysis.'
    },
    stages: [
      { id: 'st1', title: 'Understand the research question', weight: 10, statusLine: 'Analyzing the question.',
        tasks: [ { id: 't11', label: 'Parse the question' }, { id: 't12', label: 'Define scope' } ] },
      { id: 'st2', title: 'Identify useful sources', weight: 15, statusLine: 'Identifying useful sources.',
        tasks: [ { id: 't21', label: 'Scan demo channels' } ] },
      { id: 'st3', title: 'Collect evidence', weight: 25, statusLine: 'Gathering sources.',
        tasks: [ { id: 't31', label: 'Fetch placeholder entries' } ] },
      { id: 'st4', title: 'Verify and cross-check claims', weight: 20, statusLine: 'Validating evidence.',
        tasks: [ { id: 't41', label: 'Mark placeholder statuses' } ] },
      { id: 'st5', title: 'Compare relevant findings', weight: 15, statusLine: 'Comparing findings.',
        tasks: [ { id: 't51', label: 'Review demo evidence' } ] },
      { id: 'st6', title: 'Prepare the final report', weight: 15, statusLine: 'Preparing the report.',
        tasks: [ { id: 't61', label: 'Assemble placeholder report' } ] }
    ],
    sources: [
      { id: 'g1', type: 'web',  title: 'Placeholder evidence entry (demo)', domain: 'example.org', url: 'https://example.org/', summary: 'Demonstration placeholder. A real runtime would replace this with an actual fetched source.', relevance: 50, verification: 'unverified', appearAt: 0 },
      { id: 'g2', type: 'docs', title: 'Placeholder documentation entry (demo)', domain: 'example.com', url: null, summary: 'Demonstration placeholder with no link available - exercises the no-link source state.', relevance: 45, verification: 'unverified', appearAt: 1 }
    ],
    findings: {
      key: [
        { text: 'Demonstration placeholder finding. When connected to the real JARVIS research runtime, this section lists the actual key findings for your question.', refs: ['g1'] }
      ],
      supporting: [
        { text: 'Demonstration placeholder supporting evidence. Replace via the integration layer documented in INTEGRATION.md.', refs: [] }
      ],
      conflicting: [
        { text: 'No conflicting evidence recorded in this demonstration pipeline.', refs: [] }
      ],
      uncertainties: [
        { text: 'Demonstration placeholder uncertainty entry.', refs: [] }
      ],
      conclusions: [
        { text: 'Demonstration placeholder conclusion. The pipeline always completes so the report state can be reviewed.', refs: [] }
      ],
      open: [
        { text: 'Which JARVIS runtime events should populate this section once integrated?', refs: [] }
      ]
    }
  };

  var scenarios = { llm: llm, memory: memory, generic: generic };

  /* ----------------------------------------------------------------------
     Report builder - assembles the final report document from session data.
     ---------------------------------------------------------------------- */
  function orderRefs(findings) {
    var order = [];
    var cats = ['key', 'supporting', 'conflicting', 'uncertainties', 'conclusions', 'open'];
    cats.forEach(function (cat) {
      (findings[cat] || []).forEach(function (item) {
        (item.refs || []).forEach(function (refId) {
          if (order.indexOf(refId) === -1) order.push(refId);
        });
      });
    });
    return order;
  }

  function buildReport(session) {
    // session: { query, scenarioId, startedAt, completedAt, durationMs, choiceId,
    //            sources, findings, options, summary, confirmedOptionId, recommendedId, demoNote }
    var refOrder = orderRefs(session.findings);
    var refIndex = {};
    refOrder.forEach(function (id, i) { refIndex[id] = i + 1; });

    var recommended = null;
    if (session.options && session.options.length) {
      var wantId = session.confirmedOptionId || session.recommendedId;
      for (var i = 0; i < session.options.length; i++) {
        if (session.options[i].id === wantId) { recommended = session.options[i]; break; }
      }
    }

    var sections = [];
    sections.push({ heading: 'Summary', type: 'para', body: session.summary.base + (session.choiceNote ? ' ' + session.choiceNote : '') });

    if (session.findings.key && session.findings.key.length) {
      sections.push({ heading: 'Key findings', type: 'list', items: withRefs(session.findings.key, refIndex) });
    }
    if (session.findings.supporting && session.findings.supporting.length) {
      sections.push({ heading: 'Supporting evidence', type: 'list', items: withRefs(session.findings.supporting, refIndex) });
    }
    if (session.findings.conflicting && session.findings.conflicting.length) {
      sections.push({ heading: 'Conflicting evidence', type: 'list', items: withRefs(session.findings.conflicting, refIndex) });
    }
    if (recommended) {
      sections.push({
        heading: 'Recommended option', type: 'option',
        option: {
          id: recommended.id,
          name: recommended.name,
          tagline: recommended.tagline,
          evidence: recommended.evidence,
          note: session.confirmedOptionId
            ? 'You confirmed this option during the session.'
            : 'Recommended by the analysis. You have not confirmed a choice yet.'
        }
      });
    }
    if (session.findings.uncertainties && session.findings.uncertainties.length) {
      sections.push({ heading: 'Important uncertainties', type: 'list', items: withRefs(session.findings.uncertainties, refIndex) });
    }
    if (session.findings.conclusions && session.findings.conclusions.length) {
      sections.push({ heading: 'Conclusions', type: 'list', items: withRefs(session.findings.conclusions, refIndex) });
    }
    if (session.findings.open && session.findings.open.length) {
      sections.push({ heading: 'Open questions', type: 'list', items: withRefs(session.findings.open, refIndex) });
    }

    var references = refOrder.map(function (id) {
      for (var i = 0; i < session.sources.length; i++) {
        if (session.sources[i].id === id) return session.sources[i];
      }
      return null;
    }).filter(Boolean);

    return {
      title: 'Deep Research Report',
      query: session.query,
      generatedAt: session.completedAt,
      durationLabel: session.durationLabel,
      demoNote: session.demoNote,
      sections: sections,
      references: references,
      refIndex: refIndex
    };
  }

  function withRefs(items, refIndex) {
    return items.map(function (item) {
      return {
        text: item.text,
        refs: (item.refs || []).map(function (id) { return refIndex[id] || null; }).filter(Boolean)
      };
    });
  }

  /** Plain-text/Markdown export of a built report (used by "Copy report"). */
  function reportToMarkdown(report) {
    var lines = [];
    lines.push('# ' + report.title);
    lines.push('');
    lines.push('Query: ' + report.query);
    lines.push('Generated: ' + (report.generatedAt instanceof Date ? report.generatedAt.toLocaleString() : String(report.generatedAt)));
    if (report.durationLabel) lines.push('Duration: ' + report.durationLabel);
    if (report.demoNote) lines.push('');
    lines.push('Note: ' + report.demoNote);
    report.sections.forEach(function (s) {
      lines.push('');
      lines.push('## ' + s.heading);
      if (s.type === 'para') {
        lines.push(s.body);
      } else if (s.type === 'list') {
        s.items.forEach(function (it) {
          lines.push('- ' + it.text + (it.refs && it.refs.length ? ' [' + it.refs.join('][') + ']' : ''));
        });
      } else if (s.type === 'option') {
        lines.push('Option ' + s.option.id + ': ' + s.option.name);
        lines.push(s.option.tagline + ' (evidence strength: ' + s.option.evidence + ')');
        lines.push(s.option.note);
      }
    });
    if (report.references.length) {
      lines.push('');
      lines.push('## Evidence references');
      report.references.forEach(function (src, i) {
        lines.push('[' + (i + 1) + '] ' + src.title + ' - ' + src.domain + (src.url ? ' (' + src.url + ')' : ' (no link)'));
      });
    }
    lines.push('');
    lines.push('Generated by the JARVIS Deep Research UI prototype using local demonstration data. No real research was performed.');
    return lines.join('\n');
  }

  var JDR_DEMO = {
    CHANNELS: CHANNELS,
    scenarios: scenarios,
    orderRefs: orderRefs,
    buildReport: buildReport,
    reportToMarkdown: reportToMarkdown
  };
  window.JDR_DEMO = JDR_DEMO;
})();
