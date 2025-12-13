/**
 * Dice Scraper - Professional Dashboard with Detailed Event Streaming
 */

// Storage keys for localStorage
const STORAGE_KEYS = {
    filters: 'dice_scraper_filters',
    history: 'dice_scraper_search_history',
    theme: 'dice_scraper_theme'
};

const state = {
    ws: null,
    connected: false,
    scraping: false,
    reconnectAttempts: 0,
    maxReconnectAttempts: 10,
    reconnectDelay: 3000,
    currentQuery: '',
    currentLimit: 20,
    startTime: null,
    timerInterval: null,
    jobs: [],
    discoveredJobs: [],
    logs: [],
    errors: [],
    timeline: [],
    stats: { found: 0, scraped: 0, saved: 0, errors: 0 },
    pipelineStats: { detailsFetched: 0, totalSaved: 0 },
    currentStage: null,
    logFilter: '',
    autoScroll: true,
    sortBy: 'scraped_at',
    sortDir: 'desc',
    theme: 'dark',
    stageTimings: {},
    debugMessages: [],
    debugEnabled: true,
    currentPage: 1,
    itemsPerPage: 10,
    totalDbJobs: 0,
    dbSearchQuery: '',
    isLoadingFromDb: false,
    dbMode: false,  // true when viewing saved jobs from DB
    // Selection state
    selectedJobs: new Set(),  // Set of selected job IDs
    // Filter state
    activeTab: 'location',
    filters: {
        location: '',
        radius: 50,
        workType: '',           // 'remote', 'hybrid', 'onsite', ''
        employmentTypes: [],    // ['FULL_TIME', 'CONTRACT']
        minSalary: null,
        maxSalary: null,
        postedDate: ''          // 'ONE', 'THREE', 'SEVEN', 'THIRTY', ''
    },
    searchHistory: []
};

const el = {
    systemStatus: document.getElementById('systemStatus'),
    systemStatusIcon: document.getElementById('systemStatusIcon'),
    systemStatusText: document.getElementById('systemStatusText'),
    connectionCard: document.getElementById('connectionCard'),
    connectionDot: document.getElementById('connectionDot'),
    connectionLabel: document.getElementById('connectionLabel'),
    connectionHint: document.getElementById('connectionHint'),
    searchForm: document.getElementById('searchForm'),
    searchQuery: document.getElementById('searchQuery'),
    jobLimit: document.getElementById('jobLimit'),
    limitValue: document.getElementById('limitValue'),
    startBtn: document.getElementById('startBtn'),
    stopBtn: document.getElementById('stopBtn'),
    startBtnHint: document.getElementById('startBtnHint'),
    stopBtnHint: document.getElementById('stopBtnHint'),
    pageSubtitle: document.getElementById('pageSubtitle'),
    elapsedTimer: document.getElementById('elapsedTimer'),
    statFound: document.getElementById('statFound'),
    statScraped: document.getElementById('statScraped'),
    statSaved: document.getElementById('statSaved'),
    statErrors: document.getElementById('statErrors'),
    foundTrend: document.getElementById('foundTrend'),
    scrapedPercent: document.getElementById('scrapedPercent'),
    savedPercent: document.getElementById('savedPercent'),
    errorRate: document.getElementById('errorRate'),
    foundBar: document.getElementById('foundBar'),
    scrapedBar: document.getElementById('scrapedBar'),
    savedBar: document.getElementById('savedBar'),
    errorBar: document.getElementById('errorBar'),
    pipelineMessage: document.getElementById('pipelineMessage'),
    progressPercent: document.getElementById('progressPercent'),
    progressFill: document.getElementById('progressFill'),
    liveJobsFeed: document.getElementById('liveJobsFeed'),
    liveIndicator: document.getElementById('liveIndicator'),
    jobsDiscovered: document.getElementById('jobsDiscovered'),
    clearJobsFeed: document.getElementById('clearJobsFeed'),
    timeline: document.getElementById('timeline'),
    errorFeed: document.getElementById('errorFeed'),
    errorCount: document.getElementById('errorCount'),
    logConsole: document.getElementById('logConsole'),
    logFilter: document.getElementById('logFilter'),
    clearLogs: document.getElementById('clearLogs'),
    logCount: document.getElementById('logCount'),
    autoScroll: document.getElementById('autoScroll'),
    resultsBody: document.getElementById('resultsBody'),
    resultsCount: document.getElementById('resultsCount'),
    exportCSV: document.getElementById('exportCSV'),
    exportJSON: document.getElementById('exportJSON'),
    modal: document.getElementById('jobModal'),
    modalTitle: document.getElementById('modalTitle'),
    modalBody: document.getElementById('modalBody'),
    modalJobLink: document.getElementById('modalJobLink'),
    modalClose: document.getElementById('modalClose'),
    modalBackdrop: document.getElementById('modalBackdrop'),
    themeToggle: document.getElementById('themeToggle'),
    themeLabel: document.getElementById('themeLabel'),
    toastContainer: document.getElementById('toastContainer'),
    sidebar: document.getElementById('sidebar'),
    sidebarToggle: document.getElementById('sidebarToggle'),
    debugConsole: document.getElementById('debugConsole'),
    debugIndicator: document.getElementById('debugIndicator'),
    messageCount: document.getElementById('messageCount'),
    clearDebug: document.getElementById('clearDebug'),
    debugEnabled: document.getElementById('debugEnabled'),
    pagination: document.getElementById('pagination'),
    pageInfo: document.getElementById('pageInfo'),
    prevPage: document.getElementById('prevPage'),
    nextPage: document.getElementById('nextPage'),
    pageNumbers: document.getElementById('pageNumbers'),
    itemsPerPageSelect: document.getElementById('itemsPerPage'),
    // Filter elements
    locationInput: document.getElementById('locationInput'),
    radiusSelect: document.getElementById('radiusSelect'),
    workTypeGroup: document.getElementById('workTypeGroup'),
    minSalary: document.getElementById('minSalary'),
    maxSalary: document.getElementById('maxSalary'),
    activeFilters: document.getElementById('activeFilters'),
    searchHistory: document.getElementById('searchHistory'),
    historyList: document.getElementById('historyList'),
    clearHistory: document.getElementById('clearHistory'),
    locationBadge: document.getElementById('locationBadge'),
    jobtypeBadge: document.getElementById('jobtypeBadge'),
    salaryBadge: document.getElementById('salaryBadge'),
    postedBadge: document.getElementById('postedBadge'),
    // Pipeline elements
    activityFeed: document.getElementById('activityFeed'),
    activityCount: document.getElementById('activityCount'),
    clearActivity: document.getElementById('clearActivity'),
    searchWorkers: document.getElementById('searchWorkers'),
    searchQueueCount: document.getElementById('searchQueueCount'),
    detailsWorkers: document.getElementById('detailsWorkers'),
    detailsQueueCount: document.getElementById('detailsQueueCount'),
    saveWorkers: document.getElementById('saveWorkers'),
    saveQueueCount: document.getElementById('saveQueueCount'),
    throughputValue: document.getElementById('throughputValue'),
    pipelineErrors: document.getElementById('pipelineErrors'),
    pipelineRetries: document.getElementById('pipelineRetries'),
    pipelineUptime: document.getElementById('pipelineUptime'),
    // Stage status elements
    searchStatus: document.getElementById('searchStatus'),
    detailsStatus: document.getElementById('detailsStatus'),
    saveStatus: document.getElementById('saveStatus')
};

// WebSocket
function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;
    updateSystemStatus('connecting', 'Connecting to server...');

    state.ws = new WebSocket(wsUrl);

    state.ws.onopen = () => {
        state.connected = true;
        state.reconnectAttempts = 0;
        updateConnectionStatus('connected');
        updateSystemStatus('connected', 'Connected - Ready to scrape');
        updateButtonStates();
        showToast('success', 'Connected', 'WebSocket connection established');

        // Load saved jobs from database on connection
        loadJobsFromDB();
    };

    state.ws.onclose = () => {
        state.connected = false;
        updateConnectionStatus('disconnected');
        updateSystemStatus('disconnected', 'Disconnected from server');
        updateButtonStates();

        if (state.reconnectAttempts < state.maxReconnectAttempts) {
            state.reconnectAttempts++;
            updateSystemStatus('connecting', `Reconnecting (${state.reconnectAttempts}/${state.maxReconnectAttempts})...`);
            setTimeout(connectWebSocket, state.reconnectDelay);
        } else {
            showToast('error', 'Connection Failed', 'Unable to connect to server');
        }
    };

    state.ws.onerror = (e) => {
        console.error('WebSocket error:', e);
    };

    state.ws.onmessage = (event) => {
        try {
            const msg = JSON.parse(event.data);
            // Log ALL messages to debug console
            logDebugMessage(msg, 'received');
            handleMessage(msg);
        } catch (e) {
            console.error('Parse error:', e);
            logDebugMessage({ error: e.message, raw: event.data }, 'error');
        }
    };
}

function handleMessage(msg) {
    const { type, data } = msg;

    switch (type) {
        // Basic events
        case 'started': handleStarted(data); break;
        case 'progress': handleProgress(data); break;
        case 'stats': handleStats(data); break;
        case 'job': handleJob(data); break;
        case 'log': handleLog(data); break;
        case 'stage': handleStage(data); break;
        case 'complete': handleComplete(data); break;
        case 'stopped': handleStopped(data); break;
        case 'error': handleError(data); break;

        // Detailed events
        case 'scrape_started': handleScrapeStarted(data); break;
        case 'scrape_complete': handleScrapeComplete(data); break;
        case 'scrape_error': handleScrapeError(data); break;
        case 'browser_ready': handleBrowserReady(data); break;
        case 'stage_start': handleStageStart(data); break;
        case 'stage_complete': handleStageComplete(data); break;
        case 'stage_skipped': handleStageSkipped(data); break;
        case 'job_discovered': handleJobDiscovered(data); break;
        case 'job_fetch_start': handleJobFetchStart(data); break;
        case 'job_fetched': handleJobFetched(data); break;
        case 'job_fetch_error': handleJobFetchError(data); break;

        // Pipeline events
        case 'pipeline_started': handlePipelineStarted(data); break;
        case 'pipeline_stopped': handlePipelineStopped(data); break;
        case 'pipeline_stats': handlePipelineStats(data); break;

        // Search stage events
        case 'search_item_queued': handleSearchItemQueued(data); break;
        case 'search_item_started': handleSearchItemStarted(data); break;
        case 'search_item_progress': handleSearchItemProgress(data); break;
        case 'search_item_completed': handleSearchItemCompleted(data); break;
        case 'search_item_failed': handleSearchItemFailed(data); break;
        case 'search_progress': handleSearchProgress(data); break;
        case 'search_job_found': handleSearchJobFound(data); break;

        // Details stage events (stage name is "details")
        case 'details_item_queued': handleDetailItemQueued(data); break;
        case 'details_item_started': handleDetailItemStarted(data); break;
        case 'details_item_completed': handleDetailItemCompleted(data); break;
        case 'details_item_failed': handleDetailItemFailed(data); break;
        // Custom detail events
        case 'detail_fetch_start': handleDetailFetchStart(data); break;
        case 'detail_fetch_complete': handleDetailFetchComplete(data); break;

        // Save stage events (stage name is "save")
        case 'save_item_queued': handleSaveItemQueued(data); break;
        case 'save_item_started': handleSaveItemStarted(data); break;
        case 'save_item_completed': handleSaveItemCompleted(data); break;
        case 'save_item_failed': handleSaveItemFailed(data); break;
        // Custom save events
        case 'save_start': handleSaveStart(data); break;
        case 'save_complete': handleSaveComplete(data); break;
        case 'save_skipped': handleSaveSkipped(data); break;
        case 'save_error': handleSaveError(data); break;

        case 'pong': break;
        default: console.log('Unknown message type:', type, data);
    }
}

// === Detailed Event Handlers ===

function handleScrapeStarted(data) {
    state.scraping = true;
    state.startTime = Date.now();
    state.jobs = [];
    state.discoveredJobs = [];
    state.logs = [];
    state.errors = [];
    state.timeline = [];
    state.stats = { found: 0, scraped: 0, saved: 0, errors: 0 };
    state.stageTimings = {};
    state.dbMode = false;  // Switch to live scraping mode
    state.totalDbJobs = 0;
    state.dbSearchQuery = '';

    // Clear the saved jobs search input
    const savedJobsSearch = document.getElementById('savedJobsSearch');
    if (savedJobsSearch) savedJobsSearch.value = '';

    updateSystemStatus('scraping', `Scraping: ${data.query}`);
    el.pageSubtitle.textContent = `Searching: ${data.query}`;
    updateButtonStates();
    startTimer();
    resetPipeline();
    clearResults();
    clearErrorFeed();
    clearLogConsole();
    clearLiveJobsFeed();
    clearTimeline();
    setLiveIndicator(true);

    addTimelineEvent('scrape_started', `Started scraping for "${data.query}" (limit: ${data.limit})`);
    addLogEntry({ level: 'INFO', message: `Started scraping for "${data.query}"`, timestamp: data.timestamp });
}

function handleBrowserReady(data) {
    const engine = data.using_playwright ? 'Playwright' : 'Selenium';
    addTimelineEvent('browser_ready', `Browser ready: ${engine} (${data.engine})`);
    addLogEntry({ level: 'INFO', message: `Browser initialized: ${engine}`, timestamp: data.timestamp });
}

function handleStageStart(data) {
    const stageNames = {
        'browser_init': 'Initializing Browser',
        'search': 'Searching Jobs',
        'queue': 'Queueing Jobs',
        'fetch_details': 'Fetching Details',
        'save': 'Saving to Database'
    };

    state.stageTimings[data.stage] = { start: Date.now() };
    state.currentStage = data.stage;

    const stageName = stageNames[data.stage] || data.stage;
    addTimelineEvent('stage_start', `${stageName}...`, data.stage);
    setStageActive(data.stage);

    el.pipelineMessage.textContent = data.message || `${stageName}...`;

    if (data.stage === 'fetch_details' && data.total_jobs) {
        addLogEntry({ level: 'INFO', message: `Fetching details for ${data.total_jobs} jobs...`, timestamp: data.timestamp });
    }
}

function handleStageComplete(data) {
    const stageNames = {
        'browser_init': 'Browser Init',
        'search': 'Search',
        'queue': 'Queue',
        'fetch_details': 'Fetch Details',
        'save': 'Save'
    };

    if (state.stageTimings[data.stage]) {
        state.stageTimings[data.stage].end = Date.now();
        state.stageTimings[data.stage].duration = data.duration_seconds;
    }

    const stageName = stageNames[data.stage] || data.stage;
    let message = `${stageName} complete`;

    if (data.stage === 'search') {
        message += ` - Found ${data.jobs_found} jobs`;
        state.stats.found = data.jobs_found;
        if (data.total_available) {
            message += ` (${data.total_available} available)`;
        }
    } else if (data.stage === 'fetch_details') {
        message += ` - ${data.jobs_processed} processed`;
        state.stats.scraped = data.jobs_processed;
        if (data.errors > 0) {
            message += ` (${data.errors} errors)`;
        }
        if (data.avg_time_per_job) {
            message += ` [${data.avg_time_per_job}s/job]`;
        }
    } else if (data.stage === 'save') {
        message += ` - ${data.jobs_saved} saved`;
        state.stats.saved = data.jobs_saved;
    }

    message += ` (${data.duration_seconds}s)`;

    addTimelineEvent('stage_complete', message, data.stage);
    setStageComplete(data.stage);
    updateStatsDisplay();
}

function handleStageSkipped(data) {
    addTimelineEvent('stage_skipped', `${data.stage} skipped: ${data.reason}`, data.stage);
    addLogEntry({ level: 'WARNING', message: `Stage skipped: ${data.stage} - ${data.reason}`, timestamp: data.timestamp });
}

function handleJobDiscovered(data) {
    const job = data.job;
    state.discoveredJobs.push(job);
    state.stats.found = state.discoveredJobs.length;

    // Add to live feed
    addLiveJobCard(job, data.page);

    // Update stats
    el.jobsDiscovered.textContent = `${state.discoveredJobs.length} jobs found`;
    updateStatsDisplay();
}

function handleJobFetchStart(data) {
    // Update the job card to show it's being fetched
    const card = document.querySelector(`.live-job-card[data-job-id="${data.job_id}"]`);
    if (card) {
        card.classList.add('fetching');
        const status = card.querySelector('.job-card-status');
        if (status) {
            status.innerHTML = `<span class="status-fetching">Fetching details...</span>`;
        }
    }

    el.pipelineMessage.textContent = `Fetching: ${data.title.substring(0, 50)}... (${data.position}/${data.total})`;
}

function handleJobFetched(data) {
    const job = data.job;
    state.jobs.push(job);
    state.stats.scraped = state.jobs.length;

    // Update the job card to show completion
    const card = document.querySelector(`.live-job-card[data-job-id="${job.id}"]`);
    if (card) {
        card.classList.remove('fetching');
        card.classList.add('fetched');

        // Update with additional details
        const status = card.querySelector('.job-card-status');
        if (status) {
            let statusHtml = `<span class="status-complete">Fetched in ${data.duration_seconds}s</span>`;
            if (job.skills_count > 0) {
                statusHtml += ` <span class="status-skills">${job.skills_count} skills</span>`;
            }
            status.innerHTML = statusHtml;
        }

        // Add skills if available
        if (job.skills && job.skills.length > 0) {
            const skillsDiv = card.querySelector('.job-card-skills');
            if (skillsDiv) {
                skillsDiv.innerHTML = job.skills.slice(0, 3).map(s => `<span class="skill-chip">${escapeHtml(s)}</span>`).join('');
            }
        }
    }

    // Add to results table
    addJobRow(job);
    updateResultsCount();
    updateExportButtons();
    updateStatsDisplay();
}

function handleJobFetchError(data) {
    state.stats.errors++;

    // Update the job card to show error
    const card = document.querySelector(`.live-job-card[data-job-id="${data.job_id}"]`);
    if (card) {
        card.classList.remove('fetching');
        card.classList.add('error');
        const status = card.querySelector('.job-card-status');
        if (status) {
            status.innerHTML = `<span class="status-error">Error: ${escapeHtml(data.error).substring(0, 50)}</span>`;
        }
    }

    const timestamp = data.timestamp ? new Date(data.timestamp).toLocaleTimeString() : new Date().toLocaleTimeString();

    addError({
        time: timestamp,
        step: 'fetch_details',
        message: `Failed to fetch: ${data.title}`,
        location: data.job_id,
        error: data.error
    });

    // Add to timeline with timestamp
    addTimelineEvent('job_fetch_error', `[${timestamp}] Error fetching: ${data.title?.substring(0, 40) || data.job_id}... - ${data.error?.substring(0, 60) || 'Unknown error'}`);

    // Log to debug console
    logDebugMessage({
        type: 'job_fetch_error',
        job_id: data.job_id,
        title: data.title,
        error: data.error,
        timestamp: timestamp
    }, 'error');

    updateStatsDisplay();
}

function handleScrapeComplete(data) {
    state.scraping = false;
    stopTimer();
    setLiveIndicator(false);

    if (data.result) {
        state.stats.found = data.result.total_found || state.stats.found;
        state.stats.scraped = data.result.jobs_scraped || state.stats.scraped;
        state.stats.saved = data.result.jobs_saved || state.stats.saved;
        state.stats.errors = data.result.errors || state.stats.errors;
    }

    // Populate results from jobs array if present
    if (data.jobs && Array.isArray(data.jobs) && data.jobs.length > 0) {
        console.log(`ScrapeComplete: Populating ${data.jobs.length} jobs to results`);
        data.jobs.forEach(job => {
            // Check if we already have this job
            if (!state.jobs.find(j => j.id === job.id)) {
                state.jobs.push(job);
                addJobRow(job);
            }
        });
        updateResultsCount();
        updateExportButtons();
    }

    const duration = data.result?.duration_seconds || ((Date.now() - state.startTime) / 1000);
    addTimelineEvent('scrape_complete', `Complete! ${state.stats.scraped} jobs scraped in ${duration.toFixed(1)}s`);

    updateStatsDisplay();
    updateButtonStates();
    completeAllStages();

    el.pipelineMessage.textContent = `Complete! ${state.stats.scraped} jobs scraped`;
    el.progressPercent.textContent = '100%';
    el.progressFill.style.width = '100%';
    el.pageSubtitle.textContent = `Completed: ${state.stats.scraped} jobs`;

    updateSystemStatus('connected', 'Ready to scrape');
    showToast('success', 'Complete', `Scraped ${state.stats.scraped} jobs in ${duration.toFixed(1)}s`);
}

function handleScrapeError(data) {
    state.scraping = false;
    stopTimer();
    setLiveIndicator(false);

    addTimelineEvent('scrape_error', `Error: ${data.error}`);
    addError({
        time: new Date().toLocaleTimeString(),
        step: 'orchestrator',
        message: data.error
    });

    updateSystemStatus('connected', 'Ready to scrape');
    showToast('error', 'Error', data.error);
}

// === Basic Event Handlers ===

function handleStarted(data) {
    if (!state.scraping) {
        state.scraping = true;
        state.startTime = Date.now();
        state.jobs = [];
        state.discoveredJobs = [];
        state.logs = [];
        state.errors = [];
        state.timeline = [];
        state.stats = { found: 0, scraped: 0, saved: 0, errors: 0 };
        state.dbMode = false;  // Switch to live scraping mode
        state.totalDbJobs = 0;
        state.dbSearchQuery = '';

        // Clear the saved jobs search input
        const savedJobsSearch = document.getElementById('savedJobsSearch');
        if (savedJobsSearch) savedJobsSearch.value = '';

        updateSystemStatus('scraping', `Scraping: ${state.currentQuery}`);
        el.pageSubtitle.textContent = `Searching: ${state.currentQuery}`;
        updateButtonStates();
        startTimer();
        resetPipeline();
        clearResults();
        clearErrorFeed();
        clearLogConsole();
        clearLiveJobsFeed();
        clearTimeline();
        setStageActive('search');
        setLiveIndicator(true);
    }

    showToast('info', 'Started', data?.message || 'Scraping started');
}

function handleProgress(data) {
    const { stage, current, total, message, percentage } = data;
    const pct = percentage || (total > 0 ? Math.round((current / total) * 100) : 0);

    el.progressPercent.textContent = `${pct}%`;
    el.progressFill.style.width = `${pct}%`;
    el.pipelineMessage.textContent = message || `Processing...`;

    updateStageProgress(stage, current, total);
}

function handleStats(data) {
    state.stats = {
        found: data.jobs_found || 0,
        scraped: data.jobs_scraped || 0,
        saved: data.jobs_saved || 0,
        errors: data.errors || 0
    };
    updateStatsDisplay();
}

function handleJob(data) {
    state.jobs.push(data);
    addJobRow(data);
    updateResultsCount();
    updateExportButtons();
}

function handleLog(data) {
    const log = { ...data, id: Date.now() + Math.random() };
    state.logs.push(log);

    if (log.level === 'ERROR' || log.level === 'WARNING') {
        addError(log);
    }

    addLogEntry(log);
    updateLogCount();
}

function handleStage(data) {
    const { stage, active } = data;
    if (active) {
        setStageActive(stage);
        state.currentStage = stage;
    } else {
        setStageComplete(stage);
    }
}

function handleComplete(data) {
    if (!state.scraping) return;

    state.scraping = false;
    stopTimer();
    setLiveIndicator(false);

    if (data) {
        state.stats.found = data.total_found || state.stats.found;
        state.stats.scraped = data.jobs_scraped || state.stats.scraped;
        state.stats.saved = data.jobs_saved || state.stats.saved;
        state.stats.errors = data.errors || state.stats.errors;

        // If jobs were returned in the complete event and we don't have them yet, populate them
        if (data.jobs && Array.isArray(data.jobs) && data.jobs.length > 0) {
            console.log(`Complete event contains ${data.jobs.length} jobs - populating results`);
            data.jobs.forEach(job => {
                // Check if we already have this job
                if (!state.jobs.find(j => j.id === job.id || j._id === job._id)) {
                    state.jobs.push(job);
                    addJobRow(job);
                }
            });
            updateResultsCount();
            updateExportButtons();
        }

        // Also check for result object which may contain jobs
        if (data.result && data.result.jobs && Array.isArray(data.result.jobs)) {
            console.log(`Complete result contains ${data.result.jobs.length} jobs - populating results`);
            data.result.jobs.forEach(job => {
                if (!state.jobs.find(j => j.id === job.id || j._id === job._id)) {
                    state.jobs.push(job);
                    addJobRow(job);
                }
            });
            updateResultsCount();
            updateExportButtons();
        }
    }

    updateStatsDisplay();
    updateButtonStates();
    completeAllStages();

    const duration = data?.duration_seconds ? `${data.duration_seconds.toFixed(1)}s` : formatElapsed();
    el.pipelineMessage.textContent = `Complete! ${state.stats.scraped} jobs scraped in ${duration}`;
    el.progressPercent.textContent = '100%';
    el.progressFill.style.width = '100%';

    updateSystemStatus('connected', 'Ready to scrape');
    el.pageSubtitle.textContent = `Completed: ${state.stats.scraped} jobs`;

    showToast('success', 'Complete', `Scraped ${state.stats.scraped} jobs`);
}

function handleStopped(data) {
    state.scraping = false;
    stopTimer();
    setLiveIndicator(false);
    updateButtonStates();
    resetPipeline();

    updateSystemStatus('connected', 'Ready to scrape');
    el.pageSubtitle.textContent = 'Stopped by user';

    showToast('warning', 'Stopped', data?.message || 'Scraping stopped');
}

function handleError(data) {
    state.stats.errors++;
    updateStatsDisplay();

    const error = {
        id: Date.now(),
        time: new Date().toLocaleTimeString(),
        message: data.message || 'Unknown error',
        step: state.currentStage || 'unknown',
        location: data.url || data.job_id || null
    };
    addError(error);

    showToast('error', 'Error', data.message);
}

// === UI Update Functions ===

function addLiveJobCard(job, pageNum) {
    const empty = el.liveJobsFeed.querySelector('.empty-state');
    if (empty) empty.remove();

    const card = document.createElement('div');
    card.className = 'live-job-card';
    card.dataset.jobId = job.id;
    card.innerHTML = `
        <div class="job-card-header">
            <span class="job-card-page">Page ${pageNum}</span>
            <span class="job-card-time">${new Date().toLocaleTimeString()}</span>
        </div>
        <div class="job-card-title">${escapeHtml(job.title)}</div>
        <div class="job-card-company">${escapeHtml(job.company || 'Unknown')}</div>
        <div class="job-card-meta">
            ${job.location ? `<span class="job-card-location">${escapeHtml(job.location)}</span>` : ''}
            ${job.salary ? `<span class="job-card-salary">${escapeHtml(job.salary)}</span>` : ''}
        </div>
        <div class="job-card-skills"></div>
        <div class="job-card-status">
            <span class="status-pending">Discovered</span>
        </div>
    `;

    card.addEventListener('click', () => {
        const fullJob = state.jobs.find(j => j.id === job.id) || job;
        showModal(fullJob.id || job.id);
    });

    el.liveJobsFeed.insertBefore(card, el.liveJobsFeed.firstChild);

    // Limit cards to prevent memory issues
    const cards = el.liveJobsFeed.querySelectorAll('.live-job-card');
    if (cards.length > 100) {
        cards[cards.length - 1].remove();
    }
}

function clearLiveJobsFeed() {
    state.discoveredJobs = [];
    el.liveJobsFeed.innerHTML = `
        <div class="empty-state">
            <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1">
                <rect x="2" y="7" width="20" height="14" rx="2" ry="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>
            </svg>
            <p>Waiting for jobs...</p>
            <span>Jobs will appear here as they're discovered</span>
        </div>
    `;
    el.jobsDiscovered.textContent = '0 jobs found';
}

function setLiveIndicator(active) {
    if (active) {
        el.liveIndicator?.classList.add('active');
    } else {
        el.liveIndicator?.classList.remove('active');
    }
}

function addTimelineEvent(type, message, stage = null) {
    const event = {
        id: Date.now(),
        type,
        message,
        stage,
        time: new Date().toLocaleTimeString()
    };
    state.timeline.push(event);

    const empty = el.timeline?.querySelector('.empty-state');
    if (empty) empty.remove();

    if (!el.timeline) return;

    const entry = document.createElement('div');
    entry.className = `timeline-entry ${type}`;
    entry.innerHTML = `
        <span class="timeline-time">${event.time}</span>
        <span class="timeline-dot"></span>
        <span class="timeline-message">${escapeHtml(message)}</span>
    `;

    el.timeline.appendChild(entry);
    el.timeline.scrollTop = el.timeline.scrollHeight;
}

function clearTimeline() {
    state.timeline = [];
    if (el.timeline) {
        el.timeline.innerHTML = `
            <div class="empty-state">
                <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                    <circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>
                </svg>
                <p>No events yet</p>
                <span>Timeline will show here</span>
            </div>
        `;
    }
}

// Error Feed
function addError(error) {
    state.errors.push(error);

    const empty = el.errorFeed.querySelector('.empty-state');
    if (empty) empty.remove();

    const entry = document.createElement('div');
    entry.className = 'error-entry';
    entry.innerHTML = `
        <div class="error-header">
            <span class="error-time">${error.time || error.timestamp || new Date().toLocaleTimeString()}</span>
            <span class="error-step">Step: ${error.step || error.module || 'N/A'}</span>
        </div>
        <div class="error-message">${escapeHtml(error.message)}</div>
        ${error.location ? `<div class="error-location">Location: ${escapeHtml(error.location)}</div>` : ''}
    `;

    el.errorFeed.appendChild(entry);
    el.errorFeed.scrollTop = el.errorFeed.scrollHeight;
    el.errorCount.textContent = `${state.errors.length} errors`;
}

function clearErrorFeed() {
    state.errors = [];
    el.errorFeed.innerHTML = `
        <div class="empty-state">
            <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/>
            </svg>
            <p>No errors yet</p>
            <span>Errors will appear here</span>
        </div>
    `;
    el.errorCount.textContent = '0 errors';
}

// Debug Console Functions
function logDebugMessage(msg, direction = 'received') {
    if (!state.debugEnabled || !el.debugConsole) return;

    state.debugMessages.push({ msg, direction, timestamp: new Date() });

    // Remove empty state
    const empty = el.debugConsole.querySelector('.empty-state');
    if (empty) empty.remove();

    // Determine message type for color coding
    const msgType = msg.type || 'unknown';
    let typeClass = 'info';
    if (msgType.includes('error') || direction === 'error') typeClass = 'error';
    else if (msgType.includes('complete') || msgType.includes('fetched')) typeClass = 'success';
    else if (msgType.includes('start') || msgType.includes('progress')) typeClass = 'progress';
    else if (msgType.includes('discovered') || msgType.includes('job')) typeClass = 'job';
    else if (msgType === 'log') typeClass = msg.data?.level?.toLowerCase() || 'info';

    const entry = document.createElement('div');
    entry.className = `debug-entry ${typeClass} ${direction}`;

    const time = new Date().toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit', fractionalSecondDigits: 3 });
    const arrow = direction === 'received' ? '←' : direction === 'sent' ? '→' : '✕';

    // Format the message data for display
    let dataPreview = '';
    if (msg.data) {
        if (typeof msg.data === 'object') {
            const keys = Object.keys(msg.data);
            if (keys.length <= 3) {
                dataPreview = JSON.stringify(msg.data);
            } else {
                dataPreview = `{${keys.slice(0, 3).join(', ')}... +${keys.length - 3} more}`;
            }
        } else {
            dataPreview = String(msg.data);
        }
    }

    entry.innerHTML = `
        <span class="debug-time">${time}</span>
        <span class="debug-arrow ${direction}">${arrow}</span>
        <span class="debug-type">${msgType}</span>
        <span class="debug-data" title="${escapeHtml(JSON.stringify(msg.data, null, 2))}">${escapeHtml(dataPreview.substring(0, 100))}</span>
    `;

    // Make it expandable on click
    entry.addEventListener('click', () => {
        entry.classList.toggle('expanded');
        if (entry.classList.contains('expanded')) {
            let fullData = entry.querySelector('.debug-full-data');
            if (!fullData) {
                fullData = document.createElement('pre');
                fullData.className = 'debug-full-data';
                fullData.textContent = JSON.stringify(msg, null, 2);
                entry.appendChild(fullData);
            }
        }
    });

    el.debugConsole.appendChild(entry);

    // Auto-scroll to bottom
    el.debugConsole.scrollTop = el.debugConsole.scrollHeight;

    // Limit entries to prevent memory issues
    const entries = el.debugConsole.querySelectorAll('.debug-entry');
    if (entries.length > 500) {
        entries[0].remove();
    }

    // Update message count
    updateDebugCount();
}

function clearDebugConsole() {
    state.debugMessages = [];
    if (el.debugConsole) {
        el.debugConsole.innerHTML = `
            <div class="empty-state">
                <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                    <polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>
                </svg>
                <p>Waiting for WebSocket messages...</p>
                <span>All WS messages will appear here for debugging</span>
            </div>
        `;
    }
    updateDebugCount();
}

function updateDebugCount() {
    if (el.messageCount) {
        el.messageCount.textContent = `${state.debugMessages.length} messages`;
    }
}

function setDebugIndicator(active) {
    if (el.debugIndicator) {
        if (active) {
            el.debugIndicator.classList.add('active');
        } else {
            el.debugIndicator.classList.remove('active');
        }
    }
}

// Status Updates
function updateSystemStatus(status, text) {
    el.systemStatus.className = `system-status ${status}`;
    el.systemStatusText.textContent = text;
}

function updateConnectionStatus(status) {
    el.connectionCard.className = `connection-card ${status}`;

    const labels = {
        connected: 'Connected',
        disconnected: 'Disconnected',
        connecting: 'Connecting...'
    };

    const hints = {
        connected: 'Ready to start scraping',
        disconnected: 'Check server status',
        connecting: 'Establishing WebSocket connection'
    };

    el.connectionLabel.textContent = labels[status] || 'Unknown';
    el.connectionHint.textContent = hints[status] || '';
}

function updateButtonStates() {
    const canStart = state.connected && !state.scraping;
    const canStop = state.scraping;

    el.startBtn.disabled = !canStart;
    el.stopBtn.disabled = !canStop;
    el.searchQuery.disabled = state.scraping;
    el.jobLimit.disabled = state.scraping;

    if (!state.connected) {
        el.startBtnHint.textContent = 'Connect to enable';
    } else if (state.scraping) {
        el.startBtnHint.textContent = 'Scraping in progress';
    } else {
        el.startBtnHint.textContent = 'Ready to start';
    }

    el.stopBtnHint.textContent = state.scraping ? 'Click to stop' : 'Start scraping first';

    el.exportCSV.title = state.jobs.length > 0 ? 'Export to CSV' : 'Export to CSV (disabled: no data)';
    el.exportJSON.title = state.jobs.length > 0 ? 'Export to JSON' : 'Export to JSON (disabled: no data)';
}

// Stats
function updateStatsDisplay() {
    const { found, scraped, saved, errors } = state.stats;

    el.statFound.textContent = found;
    el.statScraped.textContent = scraped;
    el.statSaved.textContent = saved;
    el.statErrors.textContent = errors;

    if (found > 0) {
        el.scrapedPercent.textContent = `${Math.round((scraped / found) * 100)}%`;
        el.savedPercent.textContent = `${Math.round((saved / found) * 100)}%`;
        el.errorRate.textContent = `${Math.round((errors / found) * 100)}%`;

        el.scrapedBar.style.width = `${(scraped / found) * 100}%`;
        el.savedBar.style.width = `${(saved / found) * 100}%`;
        el.errorBar.style.width = `${(errors / found) * 100}%`;
    }

    el.foundBar.style.width = found > 0 ? '100%' : '0%';
}

// Pipeline
const stageOrder = ['Search', 'Queue', 'Details', 'Save'];
const connectorMap = { 'Search': 'connector1', 'Queue': 'connector2', 'Details': 'connector3' };
// Maps stage to the connector that leads TO it (for marking complete when stage completes)
const incomingConnectorMap = { 'Queue': 'connector1', 'Details': 'connector2', 'Save': 'connector3' };

function setStageActive(stage) {
    const stageMap = { searching: 'Search', search: 'Search', queue: 'Queue', fetching_details: 'Details', fetch_details: 'Details', details: 'Details', saving: 'Save', save: 'Save' };
    const stageId = stageMap[stage] || stage;

    document.querySelectorAll('.pipeline-stage').forEach(el => el.classList.remove('active'));
    const stageEl = document.getElementById(`stage${stageId}`);
    if (stageEl) {
        stageEl.classList.add('active');
        stageEl.classList.remove('complete');
    }

    // Activate connector animation leading to this stage
    updateConnectorAnimations(stageId);
}

function setStageComplete(stage) {
    const stageMap = { searching: 'Search', search: 'Search', queue: 'Queue', fetching_details: 'Details', fetch_details: 'Details', details: 'Details', saving: 'Save', save: 'Save' };
    const stageId = stageMap[stage] || stage;

    const stageEl = document.getElementById(`stage${stageId}`);
    if (stageEl) {
        stageEl.classList.remove('active');
        stageEl.classList.add('complete');
    }

    // Stop connector animation for this stage
    const connectorId = connectorMap[stageId];
    if (connectorId) {
        const connector = document.getElementById(connectorId);
        if (connector) connector.classList.remove('flowing');
    }

    // Mark the connector leading TO this stage as complete (green glow)
    const incomingConnectorId = incomingConnectorMap[stageId];
    if (incomingConnectorId) {
        const incomingConnector = document.getElementById(incomingConnectorId);
        if (incomingConnector) {
            incomingConnector.classList.remove('flowing');
            incomingConnector.classList.add('complete');
        }
    }
}

function updateConnectorAnimations(activeStageId) {
    // Stop all connector animations first
    document.querySelectorAll('.pipeline-connector').forEach(c => c.classList.remove('flowing'));

    // Find the index of the active stage
    const activeIndex = stageOrder.indexOf(activeStageId);

    // Activate the connector leading TO the active stage (the one before it)
    if (activeIndex > 0) {
        const prevStage = stageOrder[activeIndex - 1];
        const connectorId = connectorMap[prevStage];
        if (connectorId) {
            const connector = document.getElementById(connectorId);
            if (connector) connector.classList.add('flowing');
        }
    }
}

function updateStageCounter(stage, count) {
    const stageMap = { searching: 'search', search: 'search', queue: 'queue', fetching_details: 'details', fetch_details: 'details', details: 'details', saving: 'save', save: 'save' };
    const stageId = stageMap[stage] || stage;

    const counterEl = document.getElementById(`${stageId}Counter`);
    if (counterEl) {
        const oldCount = parseInt(counterEl.textContent) || 0;
        counterEl.textContent = count;

        if (count > 0) {
            counterEl.classList.add('visible');
            if (count !== oldCount) {
                counterEl.classList.remove('animate');
                void counterEl.offsetWidth; // Trigger reflow
                counterEl.classList.add('animate');
            }
        } else {
            counterEl.classList.remove('visible');
        }
    }
}

function updateStageProgress(stage, current, total) {
    const stageMap = { searching: 'search', search: 'search', queue: 'queue', fetching_details: 'details', fetch_details: 'details', details: 'details', saving: 'save', save: 'save' };
    const stageId = stageMap[stage] || stage;

    const progressEl = document.getElementById(`${stageId}Progress`);
    const statusEl = document.getElementById(`${stageId}Status`);

    if (progressEl && total > 0) {
        progressEl.style.width = `${(current / total) * 100}%`;
    }

    if (statusEl) {
        if (stage === 'queue') statusEl.textContent = `${current} jobs`;
        else if (stage === 'save' || stage === 'saving') statusEl.textContent = `${current} saved`;
        else statusEl.textContent = `${current}/${total}`;
    }

    // Update stage counter
    updateStageCounter(stage, current);
}

function resetPipeline() {
    document.querySelectorAll('.pipeline-stage').forEach(el => {
        el.classList.remove('active', 'complete');
    });

    // Reset connectors
    document.querySelectorAll('.pipeline-connector').forEach(c => c.classList.remove('flowing', 'complete'));

    // Reset counters
    document.querySelectorAll('.stage-counter').forEach(c => {
        c.textContent = '0';
        c.classList.remove('visible', 'animate');
    });

    ['search', 'queue', 'details', 'save'].forEach(stage => {
        const progress = document.getElementById(`${stage}Progress`);
        const status = document.getElementById(`${stage}Status`);
        if (progress) progress.style.width = '0%';
        if (status) status.textContent = stage === 'queue' ? '0 jobs' : stage === 'save' ? '0 saved' : 'Idle';
    });

    el.progressPercent.textContent = '0%';
    el.progressFill.style.width = '0%';
    el.pipelineMessage.textContent = 'Waiting to start...';
}

function completeAllStages() {
    ['Search', 'Queue', 'Details', 'Save'].forEach(stage => {
        const el = document.getElementById(`stage${stage}`);
        if (el) {
            el.classList.remove('active');
            el.classList.add('complete');
        }
    });
}

// Timer
function startTimer() {
    state.startTime = Date.now();
    state.timerInterval = setInterval(() => {
        el.elapsedTimer.textContent = formatElapsed();
    }, 1000);
}

function stopTimer() {
    if (state.timerInterval) {
        clearInterval(state.timerInterval);
        state.timerInterval = null;
    }
}

function formatElapsed() {
    if (!state.startTime) return '00:00';
    const elapsed = Math.floor((Date.now() - state.startTime) / 1000);
    const mins = Math.floor(elapsed / 60);
    const secs = elapsed % 60;
    return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
}

// Logs
function addLogEntry(log) {
    if (state.logFilter && log.level !== state.logFilter) return;

    const empty = el.logConsole.querySelector('.empty-state');
    if (empty) empty.remove();

    const entry = document.createElement('div');
    entry.className = `log-entry ${log.level}`;
    entry.innerHTML = `
        <span class="log-time">${log.timestamp || new Date().toLocaleTimeString()}</span>
        <span class="log-level">${log.level}</span>
        <span class="log-msg">${escapeHtml(log.message)}</span>
    `;

    el.logConsole.appendChild(entry);

    if (state.autoScroll) {
        el.logConsole.scrollTop = el.logConsole.scrollHeight;
    }
}

function filterLogs() {
    el.logConsole.innerHTML = '';

    const filtered = state.logs.filter(log => !state.logFilter || log.level === state.logFilter);

    if (filtered.length === 0) {
        el.logConsole.innerHTML = `
            <div class="empty-state">
                <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                    <polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>
                </svg>
                <p>${state.logFilter ? 'No matching logs' : 'No activity yet'}</p>
                <span>Logs will stream here when scraping starts</span>
            </div>
        `;
    } else {
        filtered.forEach(log => addLogEntry(log));
    }

    updateLogCount();
}

function clearLogConsole() {
    state.logs = [];
    el.logConsole.innerHTML = `
        <div class="empty-state">
            <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                <polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>
            </svg>
            <p>No activity yet</p>
            <span>Logs will stream here</span>
        </div>
    `;
    updateLogCount();
}

function updateLogCount() {
    el.logCount.textContent = `${state.logs.length} entries`;
}

// Results with Pagination
function addJobRow(job) {
    // Just re-render the current page - the job is already in state.jobs
    renderResultsPage();
}

function renderResultsPage() {
    const totalJobs = state.jobs.length;
    const totalPages = Math.ceil(totalJobs / state.itemsPerPage);

    // Ensure current page is valid
    if (state.currentPage > totalPages && totalPages > 0) {
        state.currentPage = totalPages;
    }
    if (state.currentPage < 1) {
        state.currentPage = 1;
    }

    // Calculate slice indices
    const startIndex = (state.currentPage - 1) * state.itemsPerPage;
    const endIndex = Math.min(startIndex + state.itemsPerPage, totalJobs);
    const pageJobs = state.jobs.slice(startIndex, endIndex);

    // Clear table
    el.resultsBody.innerHTML = '';

    if (pageJobs.length === 0) {
        el.resultsBody.innerHTML = `
            <tr class="empty-row">
                <td colspan="6">
                    <div class="table-empty">
                        <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1">
                            <rect x="2" y="7" width="20" height="14" rx="2" ry="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>
                        </svg>
                        <p>No jobs scraped yet</p>
                        <span>Enter a search query and click Start to begin</span>
                    </div>
                </td>
            </tr>
        `;
        updatePagination(0, 0);
        updateSelectionToolbar();
        return;
    }

    // Render rows for current page
    pageJobs.forEach(job => {
        const row = document.createElement('tr');
        const isSelected = state.selectedJobs.has(job.id);
        row.className = `job-row${isSelected ? ' selected' : ''}`;
        row.dataset.jobId = job.id;
        row.innerHTML = `
            <td class="checkbox-col">
                <label class="checkbox-wrapper">
                    <input type="checkbox" ${isSelected ? 'checked' : ''} onchange="toggleJobSelection('${job.id}', this.checked)">
                    <span class="checkbox-custom"></span>
                </label>
            </td>
            <td class="job-title">${escapeHtml(job.title || 'Unknown')}</td>
            <td>${escapeHtml(job.company_name || job.company || 'Unknown')}</td>
            <td>${formatLocation(job.location)}</td>
            <td>${formatSalary(job.salary)}</td>
            <td class="row-actions">
                <button class="btn-view" onclick="showModal('${job.id}')">View</button>
                <button class="btn-icon-delete" onclick="deleteSingleJob('${job.id}')" title="Delete job">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>
                    </svg>
                </button>
            </td>
        `;
        el.resultsBody.appendChild(row);
    });

    // Update selection toolbar
    updateSelectionToolbar();

    // Update pagination controls
    updatePagination(totalJobs, totalPages);
}

function updatePagination(totalJobs, totalPages) {
    if (!el.pagination) return;

    // Show/hide pagination based on total items
    if (totalJobs <= state.itemsPerPage) {
        el.pagination.style.display = 'none';
        return;
    }
    el.pagination.style.display = 'flex';

    // Update page info
    const startItem = ((state.currentPage - 1) * state.itemsPerPage) + 1;
    const endItem = Math.min(state.currentPage * state.itemsPerPage, totalJobs);
    if (el.pageInfo) {
        el.pageInfo.textContent = `${startItem}-${endItem} of ${totalJobs}`;
    }

    // Update prev/next buttons
    if (el.prevPage) {
        el.prevPage.disabled = state.currentPage <= 1;
    }
    if (el.nextPage) {
        el.nextPage.disabled = state.currentPage >= totalPages;
    }

    // Generate page numbers
    if (el.pageNumbers) {
        el.pageNumbers.innerHTML = '';

        const maxVisiblePages = 5;
        let startPage = Math.max(1, state.currentPage - Math.floor(maxVisiblePages / 2));
        let endPage = Math.min(totalPages, startPage + maxVisiblePages - 1);

        if (endPage - startPage < maxVisiblePages - 1) {
            startPage = Math.max(1, endPage - maxVisiblePages + 1);
        }

        // First page
        if (startPage > 1) {
            el.pageNumbers.appendChild(createPageButton(1));
            if (startPage > 2) {
                const ellipsis = document.createElement('span');
                ellipsis.className = 'page-ellipsis';
                ellipsis.textContent = '...';
                el.pageNumbers.appendChild(ellipsis);
            }
        }

        // Page numbers
        for (let i = startPage; i <= endPage; i++) {
            el.pageNumbers.appendChild(createPageButton(i));
        }

        // Last page
        if (endPage < totalPages) {
            if (endPage < totalPages - 1) {
                const ellipsis = document.createElement('span');
                ellipsis.className = 'page-ellipsis';
                ellipsis.textContent = '...';
                el.pageNumbers.appendChild(ellipsis);
            }
            el.pageNumbers.appendChild(createPageButton(totalPages));
        }
    }
}

function createPageButton(pageNum) {
    const btn = document.createElement('button');
    btn.className = `page-btn ${pageNum === state.currentPage ? 'active' : ''}`;
    btn.textContent = pageNum;
    btn.onclick = () => goToPage(pageNum);
    return btn;
}

function goToPage(page) {
    // Database mode: fetch from server
    if (state.dbMode) {
        const totalPages = Math.ceil(state.totalDbJobs / state.itemsPerPage);
        if (page < 1 || page > totalPages) return;
        loadJobsFromDB(page, state.dbSearchQuery);
        return;
    }

    // Local mode: just re-render
    const totalPages = Math.ceil(state.jobs.length / state.itemsPerPage);
    if (page < 1 || page > totalPages) return;
    state.currentPage = page;
    renderResultsPage();
}

function prevPage() {
    goToPage(state.currentPage - 1);
}

function nextPage() {
    goToPage(state.currentPage + 1);
}

function changeItemsPerPage(value) {
    state.itemsPerPage = parseInt(value, 10);
    state.currentPage = 1; // Reset to first page

    // Database mode: fetch from server with new page size
    if (state.dbMode) {
        loadJobsFromDB(1, state.dbSearchQuery);
        return;
    }

    // Local mode: just re-render
    renderResultsPage();
}

function clearResults() {
    state.currentPage = 1;
    el.resultsBody.innerHTML = `
        <tr class="empty-row">
            <td colspan="5">
                <div class="table-empty">
                    <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1">
                        <rect x="2" y="7" width="20" height="14" rx="2" ry="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>
                    </svg>
                    <p>No jobs scraped yet</p>
                    <span>Enter a search query and click Start to begin</span>
                </div>
            </td>
        </tr>
    `;
    if (el.pagination) {
        el.pagination.style.display = 'none';
    }
}

function updateResultsCount() {
    const count = state.dbMode ? state.totalDbJobs : state.jobs.length;
    el.resultsCount.textContent = `${count} jobs`;
}

function updateExportButtons() {
    const hasData = state.jobs.length > 0;
    el.exportCSV.disabled = !hasData;
    el.exportJSON.disabled = !hasData;
    updateButtonStates();
}

function sortTable(column) {
    if (state.sortBy === column) {
        state.sortDir = state.sortDir === 'asc' ? 'desc' : 'asc';
    } else {
        state.sortBy = column;
        state.sortDir = 'asc';
    }

    // Use common sorting function
    sortJobsArray();

    state.currentPage = 1; // Reset to first page on sort
    renderResultsPage();

    // Update sort dropdown to match
    const sortSelect = document.getElementById('sortSelect');
    if (sortSelect) {
        sortSelect.value = `${state.sortBy}-${state.sortDir}`;
    }
}

// Sort from dropdown selector
function sortBySelect(value) {
    if (!value) return;

    const [column, direction] = value.split('-');
    state.sortBy = column;
    state.sortDir = direction;

    // Use common sorting function
    sortJobsArray();

    state.currentPage = 1;
    renderResultsPage();
}

// Modal
function showModal(jobId) {
    const job = state.jobs.find(j => j.id === jobId) || state.discoveredJobs.find(j => j.id === jobId);
    if (!job) return;

    el.modalTitle.textContent = job.title || 'Job Details';

    // Helper to check if value is meaningful
    const hasValue = (v) => v && v !== 'N/A' && v !== 'Unknown' && v !== 'Unknown Company';

    // Build summary section
    const company = job.company_name || job.company;
    const location = formatLocation(job.location);
    const salary = formatSalary(job.salary);
    const posted = job.posted_date || job.date_posted;
    const employment = job.employment_type;

    let summaryHtml = '';
    if (hasValue(company)) {
        summaryHtml += `<div class="detail-row"><span class="detail-label">Company</span><span class="detail-value">${escapeHtml(company)}</span></div>`;
    }
    if (hasValue(location)) {
        summaryHtml += `<div class="detail-row"><span class="detail-label">Location</span><span class="detail-value">${escapeHtml(location)}</span></div>`;
    }
    if (hasValue(salary)) {
        summaryHtml += `<div class="detail-row"><span class="detail-label">Salary</span><span class="detail-value">${escapeHtml(salary)}</span></div>`;
    }
    if (hasValue(posted)) {
        summaryHtml += `<div class="detail-row"><span class="detail-label">Posted</span><span class="detail-value">${escapeHtml(posted)}</span></div>`;
    }
    if (hasValue(employment)) {
        summaryHtml += `<div class="detail-row"><span class="detail-label">Employment</span><span class="detail-value">${escapeHtml(employment)}</span></div>`;
    }
    if (job.is_remote !== undefined && job.is_remote !== null) {
        summaryHtml += `<div class="detail-row"><span class="detail-label">Remote</span><span class="detail-value">${job.is_remote ? 'Yes' : 'No'}</span></div>`;
    }

    // Description section
    let descHtml = '';
    if (job.description && job.description.length > 0) {
        descHtml = `
        <div class="detail-description">
            <h4>Description</h4>
            <p>${escapeHtml(job.description).substring(0, 500)}${job.description.length > 500 ? '...' : ''}</p>
        </div>`;
    }

    // Skills section
    let skillsHtml = '';
    if (job.skills && job.skills.length > 0) {
        skillsHtml = `
        <div class="detail-description">
            <h4>Skills</h4>
            <div class="skill-tags">
                ${job.skills.map(s => `<span class="skill-tag">${escapeHtml(s)}</span>`).join('')}
            </div>
        </div>`;
    }

    // Raw JSON section (VS Code style)
    const jsonHtml = `
        <div class="detail-json">
            <h4>
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/>
                </svg>
                Raw Data (JSON)
            </h4>
            <pre class="json-viewer">${syntaxHighlightJSON(job)}</pre>
        </div>`;

    el.modalBody.innerHTML = summaryHtml + descHtml + skillsHtml + jsonHtml;
    el.modalJobLink.href = job.detail_url || job.url || `https://www.dice.com/job-detail/${jobId}`;
    el.modal.classList.add('active');
}

function syntaxHighlightJSON(obj) {
    const json = JSON.stringify(obj, null, 2);
    return json
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/("(\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+\-]?\d+)?)/g, (match) => {
            let cls = 'json-number';
            if (/^"/.test(match)) {
                if (/:$/.test(match)) {
                    cls = 'json-key';
                } else {
                    cls = 'json-string';
                }
            } else if (/true|false/.test(match)) {
                cls = 'json-boolean';
            } else if (/null/.test(match)) {
                cls = 'json-null';
            }
            return `<span class="${cls}">${match}</span>`;
        });
}

function hideModal() {
    el.modal.classList.remove('active');
}

// Export
function exportCSV() {
    if (state.jobs.length === 0) return;
    const headers = ['Title', 'Company', 'Location', 'Salary', 'Posted', 'URL'];
    const rows = state.jobs.map(j => [
        j.title || '', j.company_name || j.company || '',
        formatLocation(j.location), formatSalary(j.salary),
        j.posted_date || j.date_posted || '',
        j.detail_url || j.url || ''
    ]);
    const csv = [headers.join(','), ...rows.map(r => r.map(c => `"${String(c).replace(/"/g, '""')}"`).join(','))].join('\n');
    download(csv, 'dice_jobs.csv', 'text/csv');
    showToast('success', 'Exported', 'CSV file downloaded');
}

function exportJSON() {
    if (state.jobs.length === 0) return;
    download(JSON.stringify(state.jobs, null, 2), 'dice_jobs.json', 'application/json');
    showToast('success', 'Exported', 'JSON file downloaded');
}

function download(content, filename, mime) {
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

// Theme
function toggleTheme() {
    const html = document.documentElement;
    const current = html.getAttribute('data-theme') || 'dark';
    const next = current === 'dark' ? 'light' : 'dark';
    html.setAttribute('data-theme', next);
    state.theme = next;
    localStorage.setItem('theme', next);
    el.themeLabel.textContent = next === 'dark' ? 'Dark Mode' : 'Light Mode';
}

function loadTheme() {
    const saved = localStorage.getItem('theme') || 'dark';
    document.documentElement.setAttribute('data-theme', saved);
    state.theme = saved;
    el.themeLabel.textContent = saved === 'dark' ? 'Dark Mode' : 'Light Mode';
}

// Toast
function showToast(type, title, message, duration = 4000) {
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    const icons = { success: '&#10004;', error: '&#10006;', warning: '&#9888;', info: '&#8505;' };
    toast.innerHTML = `
        <span class="toast-icon">${icons[type] || icons.info}</span>
        <div class="toast-content">
            <div class="toast-title">${escapeHtml(title)}</div>
            <div class="toast-message">${escapeHtml(message)}</div>
        </div>
    `;
    el.toastContainer.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateY(20px)';
        setTimeout(() => toast.remove(), 200);
    }, duration);
}

// Utils
function formatLocation(loc) {
    if (!loc) return 'N/A';
    if (typeof loc === 'string') return loc;
    if (loc.display) return loc.display;
    const parts = [];
    if (loc.city) parts.push(loc.city);
    if (loc.state) parts.push(loc.state);
    if (loc.country && loc.country !== 'US') parts.push(loc.country);
    return parts.length > 0 ? parts.join(', ') : 'N/A';
}

function formatSalary(sal) {
    if (!sal) return 'N/A';
    if (typeof sal === 'string') return sal;
    if (sal.display) return sal.display;
    if (sal.min_salary && sal.max_salary) return `$${sal.min_salary.toLocaleString()} - $${sal.max_salary.toLocaleString()}`;
    if (sal.min_salary) return `From $${sal.min_salary.toLocaleString()}`;
    if (sal.max_salary) return `Up to $${sal.max_salary.toLocaleString()}`;
    return 'N/A';
}

function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// ============ LOAD JOBS FROM DATABASE ============

async function loadJobsFromDB(page = 1, searchQuery = '') {
    if (state.isLoadingFromDb) return;

    state.isLoadingFromDb = true;
    state.dbMode = true;

    try {
        const skip = (page - 1) * state.itemsPerPage;
        const limit = state.itemsPerPage;

        // Build URL with pagination and search params
        let url = `/jobs?limit=${limit}&skip=${skip}`;
        if (searchQuery) {
            url += `&query=${encodeURIComponent(searchQuery)}`;
        }

        const response = await fetch(url);
        if (!response.ok) {
            if (response.status === 503) {
                console.log('Database not connected - no jobs to load');
                state.dbMode = false;
                state.isLoadingFromDb = false;
                return;
            }
            throw new Error(`HTTP ${response.status}`);
        }

        const data = await response.json();
        const jobs = data.jobs || [];
        const total = data.total || 0;

        // Update state
        state.jobs = jobs;
        state.totalDbJobs = total;
        state.currentPage = page;
        state.dbSearchQuery = searchQuery;

        console.log(`Loaded ${jobs.length} of ${total} jobs from database (page ${page})`);

        // Update UI
        updateResultsCount();
        updateExportButtons();
        renderDbResultsPage();

        // Update page subtitle
        if (total === 0) {
            el.pageSubtitle.textContent = searchQuery ? `No jobs found for "${searchQuery}"` : 'No saved jobs';
        } else {
            const suffix = searchQuery ? ` matching "${searchQuery}"` : '';
            el.pageSubtitle.textContent = `${total} saved jobs${suffix}`;
        }

        // Show toast only on initial load
        if (page === 1 && !searchQuery && total > 0) {
            showToast('info', 'Jobs Loaded', `${total} saved jobs in database`);
        }
    } catch (error) {
        console.error('Error loading jobs from database:', error);
        state.dbMode = false;
    } finally {
        state.isLoadingFromDb = false;
    }
}

// Render results page for database mode (server-side pagination)
function renderDbResultsPage() {
    const totalJobs = state.totalDbJobs;
    const totalPages = Math.ceil(totalJobs / state.itemsPerPage);
    const jobs = state.jobs;

    // Clear table
    el.resultsBody.innerHTML = '';

    if (jobs.length === 0) {
        el.resultsBody.innerHTML = `
            <tr class="empty-row">
                <td colspan="6">
                    <div class="table-empty">
                        <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1">
                            <rect x="2" y="7" width="20" height="14" rx="2" ry="2"/><path d="M16 21V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v16"/>
                        </svg>
                        <p>${state.dbSearchQuery ? 'No matching jobs found' : 'No saved jobs in database'}</p>
                        <span>${state.dbSearchQuery ? 'Try a different search term' : 'Start scraping to add jobs'}</span>
                    </div>
                </td>
            </tr>
        `;
        updateDbPagination(0, 0);
        updateSelectionToolbar();
        return;
    }

    // Render rows
    jobs.forEach(job => {
        const row = document.createElement('tr');
        const isSelected = state.selectedJobs.has(job.id);
        row.className = `job-row${isSelected ? ' selected' : ''}`;
        row.dataset.jobId = job.id;
        row.innerHTML = `
            <td class="checkbox-col">
                <label class="checkbox-wrapper">
                    <input type="checkbox" ${isSelected ? 'checked' : ''} onchange="toggleJobSelection('${job.id}', this.checked)">
                    <span class="checkbox-custom"></span>
                </label>
            </td>
            <td class="job-title">${escapeHtml(job.title || 'Unknown')}</td>
            <td>${escapeHtml(job.company_name || job.company || 'Unknown')}</td>
            <td>${formatLocation(job.location)}</td>
            <td>${formatSalary(job.salary)}</td>
            <td class="row-actions">
                <button class="btn-view" onclick="showModal('${job.id}')">View</button>
                <button class="btn-icon-delete" onclick="deleteSingleJob('${job.id}')" title="Delete job">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>
                    </svg>
                </button>
            </td>
        `;
        el.resultsBody.appendChild(row);
    });

    // Update selection toolbar
    updateSelectionToolbar();

    // Update pagination
    updateDbPagination(totalJobs, totalPages);
}

// Update pagination for database mode
function updateDbPagination(totalJobs, totalPages) {
    if (!el.pagination) return;

    if (totalJobs === 0 || totalPages <= 1) {
        el.pagination.style.display = totalJobs > state.itemsPerPage ? 'flex' : 'none';
        if (totalJobs <= state.itemsPerPage) return;
    }
    el.pagination.style.display = 'flex';

    // Update page info
    const startItem = ((state.currentPage - 1) * state.itemsPerPage) + 1;
    const endItem = Math.min(state.currentPage * state.itemsPerPage, totalJobs);
    if (el.pageInfo) {
        el.pageInfo.textContent = `${startItem}-${endItem} of ${totalJobs}`;
    }

    // Update prev/next buttons
    if (el.prevPage) el.prevPage.disabled = state.currentPage <= 1;
    if (el.nextPage) el.nextPage.disabled = state.currentPage >= totalPages;

    // Generate page numbers
    if (el.pageNumbers) {
        el.pageNumbers.innerHTML = '';

        const maxVisiblePages = 5;
        let startPage = Math.max(1, state.currentPage - Math.floor(maxVisiblePages / 2));
        let endPage = Math.min(totalPages, startPage + maxVisiblePages - 1);

        if (endPage - startPage < maxVisiblePages - 1) {
            startPage = Math.max(1, endPage - maxVisiblePages + 1);
        }

        if (startPage > 1) {
            el.pageNumbers.appendChild(createPageButton(1));
            if (startPage > 2) {
                const ellipsis = document.createElement('span');
                ellipsis.className = 'page-ellipsis';
                ellipsis.textContent = '...';
                el.pageNumbers.appendChild(ellipsis);
            }
        }

        for (let i = startPage; i <= endPage; i++) {
            el.pageNumbers.appendChild(createPageButton(i));
        }

        if (endPage < totalPages) {
            if (endPage < totalPages - 1) {
                const ellipsis = document.createElement('span');
                ellipsis.className = 'page-ellipsis';
                ellipsis.textContent = '...';
                el.pageNumbers.appendChild(ellipsis);
            }
            el.pageNumbers.appendChild(createPageButton(totalPages));
        }
    }
}

// Search saved jobs in database
function searchSavedJobs(query) {
    state.currentPage = 1;
    loadJobsFromDB(1, query);
}

// Debounced search handler
let searchDebounceTimer = null;
function handleSavedJobsSearch(value) {
    clearTimeout(searchDebounceTimer);
    searchDebounceTimer = setTimeout(() => {
        searchSavedJobs(value);
    }, 300);
}

// Sort the jobs array based on current sort settings
function sortJobsArray() {
    state.jobs.sort((a, b) => {
        let valA = a[state.sortBy];
        let valB = b[state.sortBy];

        // Handle date fields
        if (state.sortBy === 'scraped_at' || state.sortBy === 'created_at' || state.sortBy === 'updated_at') {
            valA = valA ? new Date(valA).getTime() : 0;
            valB = valB ? new Date(valB).getTime() : 0;
        } else {
            // Handle string fields
            valA = valA || '';
            valB = valB || '';
            if (typeof valA === 'string') valA = valA.toLowerCase();
            if (typeof valB === 'string') valB = valB.toLowerCase();
        }

        if (valA < valB) return state.sortDir === 'asc' ? -1 : 1;
        if (valA > valB) return state.sortDir === 'asc' ? 1 : -1;
        return 0;
    });
}

// ============ FILTER MANAGEMENT ============

// Initialize filter tabs and event listeners
function initFilters() {
    // Tab switching
    document.querySelectorAll('.filter-tab').forEach(tab => {
        tab.addEventListener('click', () => switchTab(tab.dataset.tab));
    });

    // Work type toggle buttons
    document.querySelectorAll('#workTypeGroup .toggle-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('#workTypeGroup .toggle-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            state.filters.workType = btn.dataset.value;
            updateFilterChips();
            updateTabBadges();
            saveFilters();
        });
    });

    // Salary preset buttons
    document.querySelectorAll('.preset-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.preset-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            el.minSalary.value = btn.dataset.min;
            state.filters.minSalary = parseInt(btn.dataset.min);
            el.maxSalary.value = '';
            state.filters.maxSalary = null;
            updateFilterChips();
            updateTabBadges();
            saveFilters();
        });
    });

    // Location and radius change handlers
    el.locationInput?.addEventListener('change', () => {
        state.filters.location = el.locationInput.value.trim();
        updateFilterChips();
        updateTabBadges();
        saveFilters();
    });

    el.radiusSelect?.addEventListener('change', () => {
        state.filters.radius = parseInt(el.radiusSelect.value);
        updateFilterChips();
        updateTabBadges();
        saveFilters();
    });

    // Employment type checkboxes
    document.querySelectorAll('input[name="empType"]').forEach(cb => {
        cb.addEventListener('change', () => {
            state.filters.employmentTypes = Array.from(
                document.querySelectorAll('input[name="empType"]:checked')
            ).map(c => c.value);
            updateFilterChips();
            updateTabBadges();
            saveFilters();
        });
    });

    // Salary inputs
    el.minSalary?.addEventListener('change', () => {
        state.filters.minSalary = el.minSalary.value ? parseInt(el.minSalary.value) : null;
        document.querySelectorAll('.preset-btn').forEach(b => b.classList.remove('active'));
        updateFilterChips();
        updateTabBadges();
        saveFilters();
    });

    el.maxSalary?.addEventListener('change', () => {
        state.filters.maxSalary = el.maxSalary.value ? parseInt(el.maxSalary.value) : null;
        document.querySelectorAll('.preset-btn').forEach(b => b.classList.remove('active'));
        updateFilterChips();
        updateTabBadges();
        saveFilters();
    });

    // Posted date radio buttons
    document.querySelectorAll('input[name="postedDate"]').forEach(radio => {
        radio.addEventListener('change', () => {
            state.filters.postedDate = radio.value;
            updateFilterChips();
            updateTabBadges();
            saveFilters();
        });
    });

    // Search history focus/blur
    el.searchQuery?.addEventListener('focus', showSearchHistory);
    el.searchQuery?.addEventListener('blur', () => {
        setTimeout(hideSearchHistory, 200);
    });

    // Clear history button
    el.clearHistory?.addEventListener('click', clearSearchHistory);

    // Load saved filters and history
    loadFilters();
    loadSearchHistory();
    updateFilterChips();
    updateTabBadges();
}

// Switch filter tab
function switchTab(tabName) {
    state.activeTab = tabName;

    // Update tab buttons
    document.querySelectorAll('.filter-tab').forEach(tab => {
        const isActive = tab.dataset.tab === tabName;
        tab.classList.toggle('active', isActive);
        tab.setAttribute('aria-selected', isActive);
    });

    // Update panels
    document.querySelectorAll('.filter-panel').forEach(panel => {
        panel.classList.toggle('active', panel.id === `panel-${tabName}`);
    });
}

// Collect current filter values from UI
function collectFilters() {
    return {
        location: el.locationInput?.value.trim() || '',
        radius: parseInt(el.radiusSelect?.value) || 50,
        workType: document.querySelector('#workTypeGroup .toggle-btn.active')?.dataset.value || '',
        employmentTypes: Array.from(
            document.querySelectorAll('input[name="empType"]:checked')
        ).map(cb => cb.value),
        minSalary: el.minSalary?.value ? parseInt(el.minSalary.value) : null,
        maxSalary: el.maxSalary?.value ? parseInt(el.maxSalary.value) : null,
        postedDate: document.querySelector('input[name="postedDate"]:checked')?.value || ''
    };
}

// Count active filters for badges
function countFiltersInTab(tabName) {
    const f = state.filters;
    switch (tabName) {
        case 'location':
            let count = 0;
            if (f.location) count++;
            if (f.workType) count++;
            return count;
        case 'jobtype':
            return f.employmentTypes.length;
        case 'salary':
            return (f.minSalary || f.maxSalary) ? 1 : 0;
        case 'posted':
            return f.postedDate ? 1 : 0;
        default:
            return 0;
    }
}

// Update tab badges
function updateTabBadges() {
    const tabs = ['location', 'jobtype', 'salary', 'posted'];
    tabs.forEach(tab => {
        const count = countFiltersInTab(tab);
        const badge = document.getElementById(`${tab}Badge`);
        if (badge) {
            badge.textContent = count > 0 ? count : '';
        }
    });
}

// Update filter chips display
function updateFilterChips() {
    if (!el.activeFilters) return;

    const chips = [];
    const f = state.filters;

    if (f.location) {
        chips.push(createFilterChip(`${f.location}, ${f.radius}mi`, 'location'));
    }
    if (f.workType) {
        const labels = { remote: 'Remote', hybrid: 'Hybrid', onsite: 'On-Site' };
        chips.push(createFilterChip(labels[f.workType] || f.workType, 'workType'));
    }
    if (f.employmentTypes.length) {
        const labels = { FULL_TIME: 'Full-time', CONTRACT: 'Contract', PART_TIME: 'Part-time', THIRD_PARTY: 'Third Party' };
        const displayLabels = f.employmentTypes.map(t => labels[t] || t).join(', ');
        chips.push(createFilterChip(displayLabels, 'employmentTypes'));
    }
    if (f.minSalary || f.maxSalary) {
        let label;
        if (f.minSalary && f.maxSalary) {
            label = `$${(f.minSalary/1000).toFixed(0)}K - $${(f.maxSalary/1000).toFixed(0)}K`;
        } else if (f.minSalary) {
            label = `$${(f.minSalary/1000).toFixed(0)}K+`;
        } else {
            label = `Up to $${(f.maxSalary/1000).toFixed(0)}K`;
        }
        chips.push(createFilterChip(label, 'salary'));
    }
    if (f.postedDate) {
        const labels = { ONE: 'Last 24h', THREE: 'Last 3 days', SEVEN: 'Last week', THIRTY: 'Last month' };
        chips.push(createFilterChip(labels[f.postedDate] || f.postedDate, 'postedDate'));
    }

    if (chips.length > 0) {
        chips.push('<button type="button" class="clear-all-btn" onclick="clearAllFilters()">Clear All</button>');
    }

    el.activeFilters.innerHTML = chips.join('');
}

// Create a filter chip HTML
function createFilterChip(label, filterKey) {
    return `<span class="filter-chip">${escapeHtml(label)}<button type="button" onclick="removeFilter('${filterKey}')">&times;</button></span>`;
}

// Remove a specific filter
function removeFilter(filterKey) {
    switch (filterKey) {
        case 'location':
            state.filters.location = '';
            if (el.locationInput) el.locationInput.value = '';
            break;
        case 'workType':
            state.filters.workType = '';
            document.querySelectorAll('#workTypeGroup .toggle-btn').forEach(btn => {
                btn.classList.toggle('active', btn.dataset.value === '');
            });
            break;
        case 'employmentTypes':
            state.filters.employmentTypes = [];
            document.querySelectorAll('input[name="empType"]').forEach(cb => cb.checked = false);
            break;
        case 'salary':
            state.filters.minSalary = null;
            state.filters.maxSalary = null;
            if (el.minSalary) el.minSalary.value = '';
            if (el.maxSalary) el.maxSalary.value = '';
            document.querySelectorAll('.preset-btn').forEach(b => b.classList.remove('active'));
            break;
        case 'postedDate':
            state.filters.postedDate = '';
            const anyTimeRadio = document.querySelector('input[name="postedDate"][value=""]');
            if (anyTimeRadio) anyTimeRadio.checked = true;
            break;
    }
    updateFilterChips();
    updateTabBadges();
    saveFilters();
}

// Clear all filters
function clearAllFilters() {
    state.filters = {
        location: '',
        radius: 50,
        workType: '',
        employmentTypes: [],
        minSalary: null,
        maxSalary: null,
        postedDate: ''
    };
    applyFiltersToUI();
    updateFilterChips();
    updateTabBadges();
    saveFilters();
}

// Apply filter state to UI elements
function applyFiltersToUI() {
    const f = state.filters;

    if (el.locationInput) el.locationInput.value = f.location;
    if (el.radiusSelect) el.radiusSelect.value = f.radius;

    // Work type
    document.querySelectorAll('#workTypeGroup .toggle-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.value === f.workType);
    });

    // Employment types
    document.querySelectorAll('input[name="empType"]').forEach(cb => {
        cb.checked = f.employmentTypes.includes(cb.value);
    });

    // Salary
    if (el.minSalary) el.minSalary.value = f.minSalary || '';
    if (el.maxSalary) el.maxSalary.value = f.maxSalary || '';

    // Posted date
    const radioToCheck = document.querySelector(`input[name="postedDate"][value="${f.postedDate}"]`);
    if (radioToCheck) radioToCheck.checked = true;
}

// Save filters to localStorage
function saveFilters() {
    localStorage.setItem(STORAGE_KEYS.filters, JSON.stringify(state.filters));
}

// Load filters from localStorage
function loadFilters() {
    try {
        const saved = localStorage.getItem(STORAGE_KEYS.filters);
        if (saved) {
            state.filters = { ...state.filters, ...JSON.parse(saved) };
            applyFiltersToUI();
        }
    } catch (e) {
        console.error('Error loading filters:', e);
    }
}

// ============ SEARCH HISTORY ============

// Save search to history
function saveToHistory(query, filters) {
    const entry = { query, filters: { ...filters }, timestamp: Date.now() };
    state.searchHistory = [entry, ...state.searchHistory.filter(h => h.query !== query)].slice(0, 10);
    localStorage.setItem(STORAGE_KEYS.history, JSON.stringify(state.searchHistory));
}

// Load search history
function loadSearchHistory() {
    try {
        const saved = localStorage.getItem(STORAGE_KEYS.history);
        state.searchHistory = saved ? JSON.parse(saved) : [];
    } catch (e) {
        console.error('Error loading search history:', e);
        state.searchHistory = [];
    }
}

// Show search history dropdown
function showSearchHistory() {
    if (!el.searchHistory || state.searchHistory.length === 0) return;

    renderSearchHistory();
    el.searchHistory.hidden = false;
}

// Hide search history dropdown
function hideSearchHistory() {
    if (el.searchHistory) {
        el.searchHistory.hidden = true;
    }
}

// Render search history items
function renderSearchHistory() {
    if (!el.historyList) return;

    if (state.searchHistory.length === 0) {
        el.historyList.innerHTML = '<div class="history-empty">No recent searches</div>';
        return;
    }

    el.historyList.innerHTML = state.searchHistory.map((item, index) => {
        const filterCount = countActiveFiltersInObject(item.filters);
        const filterText = filterCount > 0 ? `(${filterCount} filters)` : '';
        return `
            <div class="history-item" onclick="applyHistoryItem(${index})">
                <svg class="history-item-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>
                </svg>
                <span class="history-item-query">${escapeHtml(item.query)}</span>
                <span class="history-item-filters">${filterText}</span>
            </div>
        `;
    }).join('');
}

// Count active filters in a filter object
function countActiveFiltersInObject(filters) {
    if (!filters) return 0;
    let count = 0;
    if (filters.location) count++;
    if (filters.workType) count++;
    if (filters.employmentTypes && filters.employmentTypes.length) count++;
    if (filters.minSalary || filters.maxSalary) count++;
    if (filters.postedDate) count++;
    return count;
}

// Apply a history item
function applyHistoryItem(index) {
    const item = state.searchHistory[index];
    if (!item) return;

    if (el.searchQuery) el.searchQuery.value = item.query;
    if (item.filters) {
        state.filters = { ...state.filters, ...item.filters };
        applyFiltersToUI();
        updateFilterChips();
        updateTabBadges();
    }
    hideSearchHistory();
}

// Clear search history
function clearSearchHistory() {
    state.searchHistory = [];
    localStorage.removeItem(STORAGE_KEYS.history);
    renderSearchHistory();
}

// ============ KEYBOARD SHORTCUTS ============

function initKeyboardShortcuts() {
    document.addEventListener('keydown', (e) => {
        // Ctrl+K or / to focus search (when not in input)
        if ((e.ctrlKey && e.key === 'k') || (e.key === '/' && !e.target.matches('input, textarea, select'))) {
            e.preventDefault();
            el.searchQuery?.focus();
        }
        // Escape to close history dropdown or modal
        if (e.key === 'Escape') {
            hideSearchHistory();
        }
    });
}

// Event Listeners
function setupEvents() {
    // Form submit
    el.searchForm?.addEventListener('submit', (e) => {
        e.preventDefault();
        if (!state.connected || state.scraping) return;

        state.currentQuery = el.searchQuery.value.trim();
        state.currentLimit = parseInt(el.jobLimit.value, 10);

        if (!state.currentQuery) {
            showToast('warning', 'Missing Query', 'Enter a job title or keywords');
            return;
        }

        // Collect current filters
        const filters = collectFilters();
        state.filters = filters;

        // Save to search history
        saveToHistory(state.currentQuery, filters);

        // Send search with filters
        state.ws.send(JSON.stringify({
            type: 'start',
            data: {
                query: state.currentQuery,
                limit: state.currentLimit,
                filters: filters
            }
        }));
    });

    // Stop button
    el.stopBtn?.addEventListener('click', () => {
        if (!state.scraping) return;
        state.ws.send(JSON.stringify({ type: 'stop' }));
    });

    // Slider
    el.jobLimit?.addEventListener('input', () => {
        el.limitValue.textContent = el.jobLimit.value;
    });

    // Quick tags
    document.querySelectorAll('.tag[data-query]').forEach(tag => {
        tag.addEventListener('click', () => {
            el.searchQuery.value = tag.dataset.query;
            el.searchQuery.focus();
        });
    });

    // Log filter
    el.logFilter?.addEventListener('change', () => {
        state.logFilter = el.logFilter.value;
        filterLogs();
    });

    // Clear logs
    el.clearLogs?.addEventListener('click', clearLogConsole);

    // Clear jobs feed
    el.clearJobsFeed?.addEventListener('click', clearLiveJobsFeed);

    // Debug console controls
    el.clearDebug?.addEventListener('click', clearDebugConsole);
    el.debugEnabled?.addEventListener('change', () => {
        state.debugEnabled = el.debugEnabled.checked;
    });

    // Auto scroll
    el.autoScroll?.addEventListener('change', () => {
        state.autoScroll = el.autoScroll.checked;
    });

    // Table sorting
    document.querySelectorAll('.results-table th.sortable').forEach(th => {
        th.addEventListener('click', () => sortTable(th.dataset.sort));
    });

    // Export
    el.exportCSV?.addEventListener('click', exportCSV);
    el.exportJSON?.addEventListener('click', exportJSON);

    // Modal
    el.modalClose?.addEventListener('click', hideModal);
    el.modalBackdrop?.addEventListener('click', hideModal);

    // Theme
    el.themeToggle?.addEventListener('click', toggleTheme);

    // Sidebar toggle (mobile)
    el.sidebarToggle?.addEventListener('click', () => {
        el.sidebar.classList.toggle('open');
    });

    // Keyboard
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') hideModal();
        if (e.ctrlKey && e.key === 'Enter' && !state.scraping && state.connected) {
            el.searchForm?.dispatchEvent(new Event('submit'));
        }
    });

    // Heartbeat
    setInterval(() => {
        if (state.ws && state.ws.readyState === WebSocket.OPEN) {
            state.ws.send(JSON.stringify({ type: 'ping' }));
        }
    }, 30000);
}

// ============ SELECTION & DELETE FUNCTIONS ============

// Toggle selection for a single job
function toggleJobSelection(jobId, isSelected) {
    if (isSelected) {
        state.selectedJobs.add(jobId);
    } else {
        state.selectedJobs.delete(jobId);
    }

    // Update row visual state
    const row = document.querySelector(`tr[data-job-id="${jobId}"]`);
    if (row) {
        row.classList.toggle('selected', isSelected);
    }

    updateSelectionToolbar();
    updateHeaderCheckbox();
}

// Toggle select all jobs on current page
function toggleSelectAll(isSelected) {
    const currentPageJobs = getCurrentPageJobs();

    currentPageJobs.forEach(job => {
        if (isSelected) {
            state.selectedJobs.add(job.id);
        } else {
            state.selectedJobs.delete(job.id);
        }
    });

    // Update all checkboxes in the table
    document.querySelectorAll('.results-table tbody input[type="checkbox"]').forEach(checkbox => {
        checkbox.checked = isSelected;
    });

    // Update row visual states
    document.querySelectorAll('.results-table tbody tr.job-row').forEach(row => {
        row.classList.toggle('selected', isSelected);
    });

    updateSelectionToolbar();
    updateHeaderCheckbox();
}

// Get jobs on current page
function getCurrentPageJobs() {
    if (state.dbMode) {
        return state.jobs;
    } else {
        const startIndex = (state.currentPage - 1) * state.itemsPerPage;
        const endIndex = Math.min(startIndex + state.itemsPerPage, state.jobs.length);
        return state.jobs.slice(startIndex, endIndex);
    }
}

// Clear all selections
function clearSelection() {
    state.selectedJobs.clear();

    // Uncheck all checkboxes
    document.querySelectorAll('.results-table input[type="checkbox"]').forEach(checkbox => {
        checkbox.checked = false;
    });

    // Remove selected class from all rows
    document.querySelectorAll('.results-table tbody tr.selected').forEach(row => {
        row.classList.remove('selected');
    });

    updateSelectionToolbar();
    updateHeaderCheckbox();
}

// Update the selection toolbar visibility and count
function updateSelectionToolbar() {
    const countEl = document.getElementById('selectedCount');
    const deleteSelectedBtn = document.getElementById('deleteSelectedBtn');
    const clearSelectionBtn = document.getElementById('clearSelectionBtn');

    const count = state.selectedJobs.size;
    const hasSelection = count > 0;

    // Show/hide elements based on selection
    if (countEl) {
        countEl.hidden = !hasSelection;
        countEl.textContent = count;
    }
    if (deleteSelectedBtn) {
        deleteSelectedBtn.hidden = !hasSelection;
    }
    if (clearSelectionBtn) {
        clearSelectionBtn.hidden = !hasSelection;
    }
}

// Update header checkbox state
function updateHeaderCheckbox() {
    const headerCheckbox = document.getElementById('headerSelectAll');
    if (!headerCheckbox) return;

    const currentPageJobs = getCurrentPageJobs();
    if (currentPageJobs.length === 0) {
        headerCheckbox.checked = false;
        headerCheckbox.indeterminate = false;
        return;
    }

    const selectedOnPage = currentPageJobs.filter(job => state.selectedJobs.has(job.id)).length;

    headerCheckbox.checked = selectedOnPage === currentPageJobs.length;
    headerCheckbox.indeterminate = selectedOnPage > 0 && selectedOnPage < currentPageJobs.length;
}

// Delete a single job
async function deleteSingleJob(jobId) {
    if (!confirm('Are you sure you want to delete this job?')) {
        return;
    }

    try {
        const response = await fetch(`/jobs/${jobId}`, {
            method: 'DELETE'
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to delete job');
        }

        const result = await response.json();

        // Remove from local state
        state.jobs = state.jobs.filter(j => j.id !== jobId);
        state.selectedJobs.delete(jobId);

        // Update counts
        if (state.dbMode) {
            state.totalDbJobs--;
        }

        // Re-render
        if (state.dbMode) {
            renderDbResultsPage();
        } else {
            renderResultsPage();
        }

        updateResultsCount();
        showToast('Job deleted successfully', 'success');

    } catch (error) {
        console.error('Delete job error:', error);
        showToast(`Failed to delete job: ${error.message}`, 'error');
    }
}

// Delete selected jobs
async function deleteSelectedJobs() {
    const selectedIds = Array.from(state.selectedJobs);

    if (selectedIds.length === 0) {
        showToast('No jobs selected', 'warning');
        return;
    }

    if (!confirm(`Are you sure you want to delete ${selectedIds.length} selected job(s)?`)) {
        return;
    }

    try {
        const response = await fetch('/jobs', {
            method: 'DELETE',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ job_ids: selectedIds })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to delete jobs');
        }

        const result = await response.json();

        // Remove from local state
        state.jobs = state.jobs.filter(j => !state.selectedJobs.has(j.id));
        state.selectedJobs.clear();

        // Update counts
        if (state.dbMode) {
            state.totalDbJobs -= result.deleted_count;
        }

        // Re-render
        if (state.dbMode) {
            // Reload from DB to get proper pagination
            loadJobsFromDB(state.currentPage, state.dbSearchQuery);
        } else {
            renderResultsPage();
        }

        updateResultsCount();
        showToast(`${result.deleted_count} job(s) deleted successfully`, 'success');

    } catch (error) {
        console.error('Delete jobs error:', error);
        showToast(`Failed to delete jobs: ${error.message}`, 'error');
    }
}

// Show delete all confirmation modal
function showDeleteAllModal() {
    const modal = document.getElementById('deleteAllModal');
    const countEl = document.getElementById('deleteAllCount');

    if (!modal) return;

    // Set the count
    const totalCount = state.dbMode ? state.totalDbJobs : state.jobs.length;
    if (countEl) {
        countEl.textContent = totalCount;
    }

    modal.classList.add('active');
    document.body.style.overflow = 'hidden';
}

// Hide delete all confirmation modal
function hideDeleteAllModal() {
    const modal = document.getElementById('deleteAllModal');
    if (modal) {
        modal.classList.remove('active');
        document.body.style.overflow = '';
    }
}

// Confirm and execute delete all
async function confirmDeleteAll() {
    try {
        const response = await fetch('/jobs', {
            method: 'DELETE',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ delete_all: true })
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to delete all jobs');
        }

        const result = await response.json();

        // Clear local state
        state.jobs = [];
        state.selectedJobs.clear();
        state.totalDbJobs = 0;
        state.currentPage = 1;

        // Hide modal
        hideDeleteAllModal();

        // Re-render
        if (state.dbMode) {
            renderDbResultsPage();
        } else {
            renderResultsPage();
        }

        updateResultsCount();
        showToast(`All ${result.deleted_count} job(s) deleted successfully`, 'success');

    } catch (error) {
        console.error('Delete all jobs error:', error);
        showToast(`Failed to delete all jobs: ${error.message}`, 'error');
    }
}

// View Toggle for Live Jobs Feed
function initViewToggle() {
    const viewToggle = document.getElementById('feedViewToggle');
    if (!viewToggle) return;

    viewToggle.addEventListener('click', (e) => {
        const btn = e.target.closest('.view-btn');
        if (!btn) return;

        const view = btn.dataset.view;
        setFeedView(view);
    });
}

function setFeedView(view) {
    const feed = document.getElementById('liveJobsFeed');
    const buttons = document.querySelectorAll('#feedViewToggle .view-btn');

    if (feed) {
        feed.dataset.view = view;
    }

    buttons.forEach(btn => {
        btn.classList.toggle('active', btn.dataset.view === view);
    });

    // Save preference
    localStorage.setItem('dice_feed_view', view);
}

function loadFeedView() {
    const saved = localStorage.getItem('dice_feed_view');
    if (saved) {
        setFeedView(saved);
    }
}

// ========================================
// MULTI-STAGE PIPELINE EVENT HANDLERS
// ========================================

// Activity feed state
const activityState = {
    items: [],
    maxItems: 100
};

// Pipeline event handlers
function handlePipelineStarted(data) {
    // Clear state for new pipeline run
    state.discoveredJobs = [];
    state.stats = { found: 0, scraped: 0, saved: 0, errors: 0 };
    updateStatsDisplay();

    // Clear feeds
    clearActivityFeed();
    clearLiveJobsFeed();

    // Reset pipeline stages
    resetPipeline();

    // Add startup activity
    addActivityItem('pipeline', 'Pipeline Started', `Workers: Search=${data.search_workers || 1}, Details=${data.detail_workers || 3}, Save=${data.save_workers || 2}`, 'processing');
}

function handlePipelineStopped(data) {
    addActivityItem('pipeline', 'Pipeline Stopped', data.timestamp || new Date().toISOString(), 'completed');
}

function handlePipelineStats(data) {
    const stats = data.stats;
    const queues = data.queues;

    // Update queue counts using the correct element IDs
    if (el.searchQueueCount) {
        el.searchQueueCount.textContent = `${queues.search || 0} queued`;
        el.searchQueueCount.classList.toggle('has-items', (queues.search || 0) > 0);
    }
    if (el.detailsQueueCount) {
        el.detailsQueueCount.textContent = `${queues.details || 0} queued`;
        el.detailsQueueCount.classList.toggle('has-items', (queues.details || 0) > 0);
    }
    if (el.saveQueueCount) {
        el.saveQueueCount.textContent = `${queues.save || 0} queued`;
        el.saveQueueCount.classList.toggle('has-items', (queues.save || 0) > 0);
    }

    // Update stats bar
    if (el.throughputValue && stats.throughput) {
        el.throughputValue.textContent = `${stats.throughput.jobs_per_minute.toFixed(1)} jobs/min`;
    }
    if (el.pipelineErrors && stats.errors) {
        const totalErrors = stats.errors.search_errors + stats.errors.detail_errors + stats.errors.save_errors;
        el.pipelineErrors.textContent = totalErrors;
        el.pipelineErrors.classList.toggle('danger', totalErrors > 0);
    }
    if (el.pipelineRetries && stats.errors) {
        el.pipelineRetries.textContent = stats.errors.total_retries || 0;
    }
    if (el.pipelineUptime) {
        el.pipelineUptime.textContent = formatDuration(stats.uptime_seconds || 0);
    }

    // Update worker statuses
    if (data.workers) {
        updateWorkerStatus('search', data.workers.search || []);
        updateWorkerStatus('details', data.workers.details || []);
        updateWorkerStatus('save', data.workers.save || []);
    }

    // Update overall progress based on throughput data
    if (stats.throughput) {
        const found = state.stats.found || state.discoveredJobs.length;
        const saved = stats.throughput.jobs_saved || 0;

        if (found > 0) {
            const progress = Math.min(100, Math.round((saved / found) * 100));
            if (el.progressFill) {
                el.progressFill.style.width = `${progress}%`;
            }
            if (el.progressPercent) {
                el.progressPercent.textContent = `${progress}%`;
            }
        }
    }
}

// Search stage handlers
function handleSearchItemQueued(data) {
    // Support both direct data (from WebSocket) and nested data (from pipeline)
    const query = data.query || data.item?.data?.query || 'Unknown';
    const limit = data.limit || data.item?.data?.limit || '?';

    // Clear live jobs feed for new search
    state.discoveredJobs = [];
    state.stats = { found: 0, scraped: 0, saved: 0, errors: 0 };
    state.pipelineStats = { detailsFetched: 0, totalSaved: 0 };
    updateStatsDisplay();
    clearLiveJobsFeed();

    // Reset stage status displays
    if (el.searchStatus) el.searchStatus.textContent = 'Waiting';
    if (el.detailsStatus) el.detailsStatus.textContent = 'Waiting';
    if (el.saveStatus) el.saveStatus.textContent = '0 saved';

    addActivityItem('search', 'Search Queued', `"${query}" (limit: ${limit})`, 'queued');
    incrementQueueCount('search');

    // Update UI status
    el.pageSubtitle.textContent = `Searching: ${query}`;
    el.pipelineMessage.textContent = `Queued: "${query}"`;
}

function handleSearchItemStarted(data) {
    // Support both direct data (from WebSocket) and nested data (from pipeline)
    const query = data.query || data.item?.data?.query || 'Unknown';
    addActivityItem('search', 'Search Started', `"${query}"`, 'processing');
    setStageActive('search');

    // Start timer
    state.scraping = true;
    state.startTime = Date.now();
    startTimer();
}

function handleSearchItemProgress(data) {
    const jobsFound = data.jobs_found || 0;
    const message = data.message || `Found ${jobsFound} jobs`;
    el.pipelineMessage.textContent = message;
    if (jobsFound > 0) {
        state.stats.found = jobsFound;
        updateStatsDisplay();
    }
}

function handleSearchItemCompleted(data) {
    const item = data.item || {};
    const result = data.result || {};
    const jobsFound = result.jobs_found || item.metadata?.jobs_found || '?';
    const duration = item.processing_time_ms ? (item.processing_time_ms / 1000).toFixed(1) : '?';
    addActivityItem('search', 'Search Complete', `${jobsFound} jobs in ${duration}s`, 'completed');

    // Update search status with result
    if (el.searchStatus) {
        el.searchStatus.textContent = `${jobsFound} jobs found`;
    }

    setStageComplete('search');
    decrementQueueCount('search');
}

function handleSearchItemFailed(data) {
    const error = data.error || 'Unknown error';
    addActivityItem('error', 'Search Failed', error, 'failed');
    addErrorToFeed('search', error);
    decrementQueueCount('search');
}

function handleSearchProgress(data) {
    const message = data.message || 'Searching...';
    const phase = data.phase || '';
    const jobsFound = data.jobs_found || 0;

    el.pipelineMessage.textContent = message;

    // Update stage status
    const searchStatus = document.getElementById('searchStatus');
    if (searchStatus) {
        searchStatus.textContent = message.length > 30 ? message.substring(0, 30) + '...' : message;
    }

    if (jobsFound > 0) {
        state.stats.found = jobsFound;
        updateStatsDisplay();
    }

    // Add activity for significant phases
    if (phase === 'browser_ready') {
        addActivityItem('search', 'Browser Ready', message, 'processing');
    } else if (phase === 'complete') {
        addActivityItem('search', 'Search Done', `Found ${jobsFound} jobs`, 'completed');
    }
}

function handleSearchJobFound(data) {
    const rawJob = data.job || {};

    // Normalize job object (backend uses company_name, frontend expects company)
    const job = {
        id: rawJob.id || '',
        title: rawJob.title || 'Unknown',
        company: rawJob.company_name || rawJob.company || 'Unknown',
        location: rawJob.location || '',
        salary: rawJob.salary || '',
        detail_url: rawJob.detail_url || ''
    };

    // Add to discovered jobs
    state.discoveredJobs.push(job);
    state.stats.found = state.discoveredJobs.length;
    updateStatsDisplay();

    // Add to live jobs feed
    addLiveJobCard(job, data.page || 1);

    // Update job count display
    if (el.jobsDiscovered) {
        el.jobsDiscovered.textContent = `${state.discoveredJobs.length} jobs found`;
    }

    // Update the search counter
    const searchCounter = document.getElementById('searchCounter');
    if (searchCounter) {
        searchCounter.textContent = state.stats.found;
    }

    // Add to activity feed (only every 5th job to avoid spam)
    if (state.discoveredJobs.length % 5 === 1 || state.discoveredJobs.length <= 3) {
        addActivityItem('search', 'Job Found', `${job.title} @ ${job.company}`, 'completed');
    }
}

// Details stage handlers
function handleDetailItemQueued(data) {
    const item = data.item || {};
    const itemData = item.data || {};
    const title = itemData.title || 'Unknown';
    const company = itemData.company || 'Unknown';
    addActivityItem('detail', 'Queued for Details', `${title} @ ${company}`, 'queued');
    incrementQueueCount('details');
}

function handleDetailItemStarted(data) {
    const item = data.item || {};
    const itemData = item.data || {};
    const title = itemData.title || 'Unknown';
    addActivityItem('detail', 'Fetching Details', `${title}`, 'processing');
    setStageActive('details');

    // Update status to show activity
    if (el.detailsStatus) {
        el.detailsStatus.textContent = 'Fetching...';
    }
}

function handleDetailFetchStart(data) {
    const title = data.title || 'Unknown';
    addActivityItem('detail', 'Fetching', `${title}`, 'processing');
    setStageActive('details');
}

function handleDetailItemCompleted(data) {
    const item = data.item || {};
    const itemData = item.data || {};
    const title = itemData.title || 'Unknown';
    addActivityItem('detail', 'Details Complete', `${title}`, 'completed');
    state.stats.scraped++;
    state.pipelineStats.detailsFetched++;
    updateStatsDisplay();

    // Update details stage status with count
    if (el.detailsStatus) {
        el.detailsStatus.textContent = `${state.pipelineStats.detailsFetched} fetched`;
    }

    setStageComplete('details');
    decrementQueueCount('details');
}

function handleDetailFetchComplete(data) {
    const title = data.title || 'Unknown';
    const skillsCount = data.skills_count || 0;
    const skills = skillsCount > 0 ? ` (${skillsCount} skills)` : '';
    addActivityItem('detail', 'Details Fetched', `${title}${skills}`, 'completed');
}

function handleDetailItemFailed(data) {
    const item = data.item || {};
    const itemData = item.data || {};
    const title = itemData.title || 'Unknown';
    const error = data.error || 'Unknown error';
    addActivityItem('error', 'Detail Failed', `${title}: ${error}`, 'failed');
    addErrorToFeed('details', error);
    state.stats.errors++;
    updateStatsDisplay();
    decrementQueueCount('details');
}

// Save stage handlers
function handleSaveItemQueued(data) {
    const item = data.item || {};
    const itemData = item.data || {};
    const title = itemData.title || 'Unknown';
    addActivityItem('save', 'Queued for Save', `${title}`, 'queued');
    incrementQueueCount('save');
}

function handleSaveItemStarted(data) {
    const item = data.item || {};
    const itemData = item.data || {};
    const title = itemData.title || 'Unknown';
    addActivityItem('save', 'Saving to DB', `${title}`, 'processing');
    setStageActive('save');

    // Update status to show activity
    if (el.saveStatus) {
        el.saveStatus.textContent = 'Saving...';
    }
}

function handleSaveItemCompleted(data) {
    const item = data.item || {};
    const itemData = item.data || {};
    const title = itemData.title || 'Unknown';
    addActivityItem('save', 'Saved', `${title}`, 'completed');
    state.stats.saved++;
    state.pipelineStats.totalSaved++;
    updateStatsDisplay();

    // Update save stage status with count
    if (el.saveStatus) {
        el.saveStatus.textContent = `${state.pipelineStats.totalSaved} saved`;
    }

    setStageComplete('save');
    decrementQueueCount('save');
}

function handleSaveItemFailed(data) {
    const item = data.item || {};
    const itemData = item.data || {};
    const title = itemData.title || 'Unknown';
    const error = data.error || 'Unknown error';
    addActivityItem('error', 'Save Failed', `${title}: ${error}`, 'failed');
    addErrorToFeed('save', error);
    state.stats.errors++;
    updateStatsDisplay();
    decrementQueueCount('save');
}

function handleSaveStart(data) {
    const title = data.title || 'Unknown';
    const company = data.company || 'Unknown';
    addActivityItem('save', 'Saving', `${title} @ ${company}`, 'processing');
    setStageActive('save');
}

function handleSaveComplete(data) {
    const title = data.title || 'Unknown';
    addActivityItem('save', 'Saved', `${title}`, 'completed');
}

function handleSaveSkipped(data) {
    const jobId = data.job_id || 'Unknown';
    const reason = data.reason || 'Unknown reason';
    addActivityItem('save', 'Skipped', `${jobId}: ${reason}`, 'completed');
}

function handleSaveError(data) {
    const jobId = data.job_id || 'Unknown';
    const error = data.error || 'Unknown error';
    addActivityItem('error', 'Save Error', `${jobId}: ${error}`, 'failed');
    addErrorToFeed('save', error);
}

// Activity feed functions
function addActivityItem(type, title, detail, status) {
    const time = new Date().toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' });

    const iconMap = {
        'search': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>`,
        'detail': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>`,
        'save': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/></svg>`,
        'error': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>`,
        'pipeline': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>`,
        'queue': `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><line x1="3" y1="6" x2="3.01" y2="6"/><line x1="3" y1="12" x2="3.01" y2="12"/><line x1="3" y1="18" x2="3.01" y2="18"/></svg>`
    };

    const item = {
        time,
        type,
        title,
        detail,
        status,
        icon: iconMap[type] || iconMap['queue']
    };

    activityState.items.unshift(item);
    if (activityState.items.length > activityState.maxItems) {
        activityState.items.pop();
    }

    renderActivityItem(item);
    updateActivityCount();
}

function renderActivityItem(item) {
    if (!el.activityFeed) return;

    // Clear empty state if present
    const emptyState = el.activityFeed.querySelector('.empty-state');
    if (emptyState) {
        emptyState.remove();
    }

    const html = `
        <div class="activity-item new">
            <span class="activity-time">${item.time}</span>
            <div class="activity-icon ${item.type}">${item.icon}</div>
            <div class="activity-content">
                <div class="activity-title">${escapeHtml(item.title)}</div>
                <div class="activity-detail">${escapeHtml(item.detail)}</div>
            </div>
            <span class="activity-badge ${item.status}">${item.status}</span>
        </div>
    `;

    el.activityFeed.insertAdjacentHTML('afterbegin', html);

    // Remove 'new' class after animation
    setTimeout(() => {
        const newItem = el.activityFeed.querySelector('.activity-item.new');
        if (newItem) newItem.classList.remove('new');
    }, 300);

    // Trim old items from DOM (but keep at least 1)
    while (el.activityFeed.children.length > activityState.maxItems) {
        el.activityFeed.lastElementChild.remove();
    }
}

function clearActivityFeed() {
    activityState.items = [];
    if (el.activityFeed) {
        el.activityFeed.innerHTML = `
            <div class="empty-state">
                <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
                    <polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>
                </svg>
                <p>Waiting for activity...</p>
                <span>Events will appear here as they happen</span>
            </div>
        `;
    }
    updateActivityCount();
}

function updateActivityCount() {
    if (el.activityCount) {
        const count = activityState.items.length;
        el.activityCount.textContent = `${count} event${count !== 1 ? 's' : ''}`;
    }
}

// Queue count functions
function updateQueueCount(stage, count) {
    const queueEl = document.getElementById(`${stage}QueueCount`);
    if (queueEl) {
        queueEl.textContent = `${count} queued`;
        queueEl.classList.toggle('has-items', count > 0);
    }
}

function incrementQueueCount(stage) {
    const queueEl = document.getElementById(`${stage}QueueCount`);
    if (queueEl) {
        const text = queueEl.textContent;
        const current = parseInt(text) || 0;
        queueEl.textContent = `${current + 1} queued`;
        queueEl.classList.add('has-items');
    }
}

function decrementQueueCount(stage) {
    const queueEl = document.getElementById(`${stage}QueueCount`);
    if (queueEl) {
        const text = queueEl.textContent;
        const current = parseInt(text) || 0;
        const newCount = Math.max(0, current - 1);
        queueEl.textContent = `${newCount} queued`;
        queueEl.classList.toggle('has-items', newCount > 0);
    }
}

// Worker status functions
function updateWorkerStatus(stage, workers) {
    const workersEl = document.getElementById(`${stage}Workers`);
    if (workersEl) {
        // Workers is array of objects with {status: 'processing'|'idle', ...}
        const activeCount = workers.filter(w => w && w.status === 'processing').length;
        const totalCount = workers.length;
        // Show "X active" when working, or "X workers" when idle
        if (activeCount > 0) {
            workersEl.textContent = `${activeCount} active`;
        } else {
            workersEl.textContent = `${totalCount} worker${totalCount !== 1 ? 's' : ''}`;
        }
        workersEl.classList.toggle('active', activeCount > 0);
    }
}

// Format duration helper
function formatDuration(seconds) {
    if (seconds < 60) return `${Math.floor(seconds)}s`;
    if (seconds < 3600) {
        const mins = Math.floor(seconds / 60);
        const secs = Math.floor(seconds % 60);
        return `${mins}m ${secs}s`;
    }
    const hours = Math.floor(seconds / 3600);
    const mins = Math.floor((seconds % 3600) / 60);
    return `${hours}h ${mins}m`;
}

// Add error to feed
function addErrorToFeed(stage, error) {
    if (!el.errorFeed) return;

    const html = `
        <div class="error-item">
            <span class="error-stage">${stage}</span>
            <span class="error-message">${escapeHtml(error)}</span>
            <span class="error-time">${new Date().toLocaleTimeString()}</span>
        </div>
    `;
    el.errorFeed.insertAdjacentHTML('afterbegin', html);

    // Update error count
    if (el.errorCount) {
        const count = el.errorFeed.querySelectorAll('.error-item').length;
        el.errorCount.textContent = count;
    }
}

// Initialize pipeline event listeners
function initPipelineEvents() {
    if (el.clearActivity) {
        el.clearActivity.addEventListener('click', clearActivityFeed);
    }
}

// ========================================
// END PIPELINE EVENT HANDLERS
// ========================================

// Init
function init() {
    loadTheme();
    setupEvents();
    initFilters();
    initKeyboardShortcuts();
    initViewToggle();
    initPipelineEvents();
    loadFeedView();
    updateButtonStates();
    connectWebSocket();
}

document.addEventListener('DOMContentLoaded', init);

// Global functions for inline handlers
window.showModal = showModal;
window.hideModal = hideModal;
window.goToPage = goToPage;
window.prevPage = prevPage;
window.nextPage = nextPage;
window.changeItemsPerPage = changeItemsPerPage;
window.removeFilter = removeFilter;
window.clearAllFilters = clearAllFilters;
window.applyHistoryItem = applyHistoryItem;
window.sortBySelect = sortBySelect;
window.handleSavedJobsSearch = handleSavedJobsSearch;
// Selection and delete functions
window.toggleJobSelection = toggleJobSelection;
window.toggleSelectAll = toggleSelectAll;
window.clearSelection = clearSelection;
window.deleteSingleJob = deleteSingleJob;
window.deleteSelectedJobs = deleteSelectedJobs;
window.showDeleteAllModal = showDeleteAllModal;
window.hideDeleteAllModal = hideDeleteAllModal;
window.confirmDeleteAll = confirmDeleteAll;
// Pipeline functions
window.setStageActive = setStageActive;
window.setStageComplete = setStageComplete;
window.updateStageCounter = updateStageCounter;
window.setFeedView = setFeedView;
// Activity feed functions
window.clearActivityFeed = clearActivityFeed;
window.addActivityItem = addActivityItem;
