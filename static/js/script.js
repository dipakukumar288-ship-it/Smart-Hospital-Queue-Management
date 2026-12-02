// Live queue polling for Smart Hospital Queue Management System (HS07)
// Phase 3: Plain JavaScript polling every 5 seconds using fetch() and setInterval().

// Bootstrap badge colors matching the backend STATUS_BADGES dictionary
const STATUS_BADGES = {
    "Waiting": "warning",
    "Called": "primary",
    "In Consultation": "info",
    "Completed": "success",
    "Cancelled": "secondary",
    "Skipped": "danger",
};

const ACTIVE_STATUSES = ["Waiting", "Called", "In Consultation"];
const TERMINAL_STATUSES = ["Completed", "Cancelled", "Skipped"];

// Build the Bootstrap badge class string for a given status
function getBadgeClasses(status, extraClasses = "") {
    const color = STATUS_BADGES[status] || "secondary";
    const textClass = (status === "Waiting" || status === "In Consultation") ? " text-dark" : "";
    return `badge ${extraClasses} bg-${color}${textClass}`.trim();
}

// Map each appointment status to its pill class and Font Awesome icon
const STATUS_BADGE_META = {
    "Waiting": { cls: "status-waiting", icon: "fa-clock" },
    "Called": { cls: "status-called", icon: "fa-bell" },
    "In Consultation": { cls: "status-inconsultation", icon: "fa-stethoscope" },
    "Completed": { cls: "status-completed", icon: "fa-check" },
    "Cancelled": { cls: "status-cancelled", icon: "fa-xmark" },
    "Skipped": { cls: "status-skipped", icon: "fa-forward" },
};

// Escape HTML characters before inserting text into an HTML string
function escapeHTML(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

// Return pill badge HTML with icon and status label for later UI updates
function statusBadgeHTML(status) {
    const meta = STATUS_BADGE_META[status] || { cls: "status-cancelled", icon: "fa-circle-info" };
    return `<span class="status-badge ${meta.cls}"><i class="fa-solid ${meta.icon}" aria-hidden="true"></i><span>${escapeHTML(status)}</span></span>`;
}

// Format current local time as HH:MM:SS
function formatTimeNow() {
    const now = new Date();
    return now.toTimeString().slice(0, 8);
}

// Initialize polling on the /queue/<doctor_id> page
function initLiveQueuePage() {
    const container = document.getElementById("live-queue-app");
    if (!container) return;

    const apiUrl = container.dataset.apiUrl;
    const errorBanner = document.getElementById("queue-error");
    const pausedBanner = document.getElementById("queue-paused-banner");
    const nowServingEl = document.getElementById("now-serving-token");
    const myTokenEl = document.getElementById("my-token");
    const myPositionEl = document.getElementById("my-position");
    const myWaitEl = document.getElementById("my-wait");
    const waitingCountEl = document.getElementById("waiting-count");
    const queueListEl = document.getElementById("queue-list");
    const lastUpdatedEl = document.getElementById("last-updated");
    const liveDotEl = document.getElementById("live-dot");

    let lastServingText = nowServingEl.textContent.trim();

    function animateServingToken(nextText) {
        if (nextText === lastServingText) return;
        lastServingText = nextText;
        nowServingEl.classList.add("token-slide-out");
        setTimeout(() => {
            nowServingEl.textContent = nextText;
            nowServingEl.classList.remove("token-slide-out");
            nowServingEl.classList.add("token-slide-in");
            requestAnimationFrame(() => {
                nowServingEl.classList.remove("token-slide-in");
            });
        }, 180);
    }

    async function pollQueue() {
        try {
            const response = await fetch(apiUrl, { headers: { Accept: "application/json" } });
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }
            const data = await response.json();

            // Hide reconnecting banner once fetch succeeds
            errorBanner.classList.add("d-none");

            // Toggle doctor break banner when doctor is paused
            if (pausedBanner) {
                pausedBanner.classList.toggle("d-none", !data.is_paused);
            }

            // Update Now Serving banner with slide animation when token changes
            animateServingToken(data.now_serving || "No one yet");
            waitingCountEl.textContent = `${data.waiting_count} waiting`;

            // Find the patient's active appointment token (or any matching token)
            const myActiveItem = data.queue.find(
                (item) => item.is_mine && ACTIVE_STATUSES.includes(item.status)
            );
            const myAnyItem = myActiveItem || data.queue.find((item) => item.is_mine);

            myTokenEl.textContent = myAnyItem ? myAnyItem.token : "--";
            myPositionEl.textContent = data.my_position !== null ? `#${data.my_position}` : "--";
            myWaitEl.textContent = data.my_wait_minutes !== null ? `${data.my_wait_minutes} min` : "--";

            // Sort active rows above Completed, Cancelled, and Skipped rows
            const activeRows = data.queue.filter((item) => !TERMINAL_STATUSES.includes(item.status));
            const doneRows = data.queue.filter((item) => TERMINAL_STATUSES.includes(item.status));
            const sortedQueue = [...activeRows, ...doneRows];

            // Render the queue list without exposing any other patient's name
            queueListEl.innerHTML = "";
            if (sortedQueue.length === 0) {
                const emptyLi = document.createElement("li");
                emptyLi.className = "list-group-item text-muted text-center py-4";
                emptyLi.textContent = "No appointments in the queue for this date yet.";
                queueListEl.appendChild(emptyLi);
            } else {
                sortedQueue.forEach((item) => {
                    const li = document.createElement("li");
                    li.className = "list-group-item d-flex justify-content-between align-items-center py-3";
                    if (item.is_mine) {
                        li.classList.add("queue-row-mine", "fw-semibold");
                    }
                    if (TERMINAL_STATUSES.includes(item.status)) {
                        li.classList.add("queue-row-done");
                    }

                    const leftWrap = document.createElement("div");
                    leftWrap.className = "d-flex align-items-center gap-2";

                    const tokenSpan = document.createElement("span");
                    tokenSpan.className = "token-text fs-5 fw-bold";
                    tokenSpan.textContent = item.token;
                    leftWrap.appendChild(tokenSpan);

                    if (item.is_mine) {
                        const youBadge = document.createElement("span");
                        youBadge.className = "you-pill";
                        youBadge.textContent = "You";
                        leftWrap.appendChild(youBadge);
                    }

                    const badgeWrap = document.createElement("div");
                    badgeWrap.innerHTML = statusBadgeHTML(item.status);

                    li.appendChild(leftWrap);
                    li.appendChild(badgeWrap.firstElementChild);
                    queueListEl.appendChild(li);
                });
            }

            lastUpdatedEl.textContent = `Last updated: ${formatTimeNow()}`;
            if (liveDotEl) {
                liveDotEl.classList.add("blink");
                setTimeout(() => liveDotEl.classList.remove("blink"), 200);
            }
        } catch (err) {
            // Show quiet error badge and keep polling every 5 seconds
            errorBanner.textContent = "Reconnecting...";
            errorBanner.classList.remove("d-none");
        }
    }

    // Fetch immediately on load, then every 5 seconds
    pollQueue();
    setInterval(pollQueue, 5000);
}

// Initialize polling on the /appointment/<id> boarding pass page
function initAppointmentTracker() {
    const tracker = document.getElementById("appointment-tracker");
    if (!tracker) return;

    const apiUrl = tracker.dataset.apiUrl;
    const roomNo = tracker.dataset.roomNo;
    const initialStatus = tracker.dataset.status;

    const boardingCardEl = document.getElementById("boarding-pass-card");
    const statusBadgeEl = document.getElementById("appt-status-badge");
    const patientsAheadEl = document.getElementById("appt-patients-ahead");
    const estimatedWaitEl = document.getElementById("appt-estimated-wait");
    const nowServingEl = document.getElementById("appt-now-serving");
    const limitWrapEl = document.getElementById("appt-time-limit");
    const limitMinsEl = document.getElementById("appt-limit-mins");
    const calledAlertEl = document.getElementById("called-alert");
    const stateNoteEl = document.getElementById("state-note");
    const dotsEl = document.getElementById("position-dots");

    let hasVibrated = false;
    let timerId = null;

    const stateClasses = [
        "ticket-called",
        "ticket-inconsultation",
        "ticket-completed",
        "ticket-cancelled",
        "ticket-skipped",
    ];

    function renderPositionDots(aheadCount) {
        if (!dotsEl) return;
        dotsEl.innerHTML = "";
        const cappedAhead = Math.min(Math.max(0, aheadCount), 20);
        for (let i = 0; i < cappedAhead; i++) {
            const dot = document.createElement("span");
            dot.className = "position-dot";
            dotsEl.appendChild(dot);
        }
        const meDot = document.createElement("span");
        meDot.className = "position-dot position-dot-me";
        meDot.title = "You";
        dotsEl.appendChild(meDot);
    }

    function applyTicketState(status) {
        if (boardingCardEl) {
            boardingCardEl.classList.remove(...stateClasses);
        }

        if (status === "Called") {
            if (boardingCardEl) boardingCardEl.classList.add("ticket-called");
            if (calledAlertEl) calledAlertEl.classList.remove("d-none");
            if (stateNoteEl) stateNoteEl.classList.add("d-none");
            if (!hasVibrated && navigator.vibrate) {
                navigator.vibrate([200, 100, 200]);
                hasVibrated = true;
            }
            return;
        }

        if (calledAlertEl) calledAlertEl.classList.add("d-none");
        if (!stateNoteEl) return;

        stateNoteEl.className = "alert mb-3";
        if (status === "In Consultation") {
            if (boardingCardEl) boardingCardEl.classList.add("ticket-inconsultation");
            stateNoteEl.classList.add("alert-info");
            stateNoteEl.textContent = "In consultation";
        } else if (status === "Completed") {
            if (boardingCardEl) boardingCardEl.classList.add("ticket-completed");
            stateNoteEl.classList.add("alert-success");
            stateNoteEl.textContent = "Visit completed";
        } else if (status === "Cancelled") {
            if (boardingCardEl) boardingCardEl.classList.add("ticket-cancelled");
            stateNoteEl.classList.add("alert-secondary");
            stateNoteEl.textContent = "This appointment was cancelled";
        } else if (status === "Skipped") {
            if (boardingCardEl) boardingCardEl.classList.add("ticket-skipped");
            stateNoteEl.classList.add("alert-danger");
            stateNoteEl.textContent = "Token skipped — please speak to reception";
        } else {
            stateNoteEl.classList.add("d-none");
        }
    }

    // Apply initial takeover/vibrate if already Called on load
    applyTicketState(initialStatus);

    // If the appointment is already finished/cancelled/skipped, no need to poll
    if (TERMINAL_STATUSES.includes(initialStatus)) return;

    async function pollStatus() {
        try {
            const response = await fetch(apiUrl, { headers: { Accept: "application/json" } });
            if (!response.ok) return;
            const data = await response.json();

            const meta = STATUS_BADGE_META[data.status] || { cls: "status-cancelled", icon: "fa-circle-info" };
            statusBadgeEl.className = `status-badge ${meta.cls}`;
            statusBadgeEl.innerHTML = `<i class="fa-solid ${meta.icon}" aria-hidden="true"></i><span>${escapeHTML(data.status)}</span>`;

            patientsAheadEl.textContent = data.patients_ahead;
            estimatedWaitEl.textContent = `about ${data.estimated_minutes} min`;
            nowServingEl.textContent = data.now_serving || "No one yet";
            if (limitWrapEl && limitMinsEl) {
                if (data.time_limit_minutes) {
                    limitMinsEl.textContent = data.time_limit_minutes;
                    limitWrapEl.classList.remove("d-none");
                } else {
                    limitWrapEl.classList.add("d-none");
                }
            }
            renderPositionDots(data.patients_ahead);
            applyTicketState(data.status);

            const cancelFormEl = document.getElementById("appt-cancel-form");
            if (cancelFormEl && data.status !== "Waiting") {
                cancelFormEl.classList.add("d-none");
            }

            // Stop polling once the appointment reaches a terminal status
            if (TERMINAL_STATUSES.includes(data.status) && timerId !== null) {
                clearInterval(timerId);
            }
        } catch (err) {
            // Silently ignore transient errors and retry on the next interval
        }
    }

    timerId = setInterval(pollStatus, 5000);
}

// Initialize 10-second polling and Chart.js charts on /admin dashboard
function initAdminDashboard() {
    const appEl = document.getElementById("admin-dashboard-app");
    if (!appEl || typeof Chart === "undefined") return;

    const apiUrl = appEl.dataset.apiUrl;
    const errorBanner = document.getElementById("admin-error");
    const liveDot = document.getElementById("admin-live-dot");
    const totalEl = document.getElementById("stat-total-today");
    const completedEl = document.getElementById("stat-completed");
    const waitingEl = document.getElementById("stat-waiting");
    const avgWaitEl = document.getElementById("stat-avg-wait");
    const cancelledEl = document.getElementById("stat-cancelled");
    const skippedEl = document.getElementById("stat-skipped");

    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let isFirstPoll = true;

    const statusChartColors = {
        "Waiting": "#F59E0B",
        "Called": "#1E40AF",
        "In Consultation": "#0891B2",
        "Completed": "#16A34A",
        "Cancelled": "#64748B",
        "Skipped": "#DC2626",
    };

    const gridOptions = {
        color: "#E2E8F0",
        drawBorder: false,
    };

    // Create the three Chart.js instances once and update them in place
    const perDoctorChart = new Chart(document.getElementById("perDoctorChart"), {
        type: "bar",
        data: {
            labels: [],
            datasets: [
                {
                    label: "Patients",
                    data: [],
                    backgroundColor: "#0B7A75",
                    hoverBackgroundColor: "#5EC4BE",
                    borderRadius: 8,
                    borderSkipped: false,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: { backgroundColor: "#0F172A", padding: 10, cornerRadius: 8 },
            },
            scales: {
                x: { grid: { display: false } },
                y: { beginAtZero: true, ticks: { precision: 0 }, grid: gridOptions },
            },
        },
    });

    const hourlyLoadChart = new Chart(document.getElementById("hourlyLoadChart"), {
        type: "line",
        data: {
            labels: [],
            datasets: [
                {
                    label: "Appointments",
                    data: [],
                    borderColor: "#0B7A75",
                    backgroundColor: "rgba(94, 196, 190, 0.25)",
                    pointBackgroundColor: "#0B7A75",
                    pointHoverBackgroundColor: "#5EC4BE",
                    fill: true,
                    tension: 0.3,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: { backgroundColor: "#0F172A", padding: 10, cornerRadius: 8 },
            },
            scales: {
                x: { grid: { display: false } },
                y: { beginAtZero: true, ticks: { precision: 0 }, grid: gridOptions },
            },
        },
    });

    const statusBreakdownChart = new Chart(document.getElementById("statusBreakdownChart"), {
        type: "doughnut",
        data: {
            labels: [],
            datasets: [
                {
                    data: [],
                    backgroundColor: [],
                    borderWidth: 0,
                },
            ],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: "65%",
            plugins: {
                legend: { position: "bottom", labels: { boxWidth: 12, padding: 12 } },
                tooltip: { backgroundColor: "#0F172A", padding: 10, cornerRadius: 8 },
            },
        },
    });

    function animateCountUp(el, targetValue, isDecimal) {
        if (!el) return;
        const target = Number(targetValue) || 0;
        if (prefersReducedMotion || target === 0) {
            el.textContent = isDecimal ? target : Math.round(target);
            return;
        }
        const duration = 500;
        const start = performance.now();
        function step(now) {
            const progress = Math.min((now - start) / duration, 1);
            const current = target * progress;
            el.textContent = isDecimal ? current.toFixed(1) : Math.round(current);
            if (progress < 1) {
                requestAnimationFrame(step);
            } else {
                el.textContent = targetValue;
            }
        }
        requestAnimationFrame(step);
    }

    async function pollAdminStats() {
        try {
            const response = await fetch(apiUrl, { headers: { Accept: "application/json" } });
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }
            const data = await response.json();
            errorBanner.classList.add("d-none");

            // Count up from 0 on first load (500ms), then update directly
            if (isFirstPoll) {
                isFirstPoll = false;
                animateCountUp(totalEl, data.total_today, false);
                animateCountUp(completedEl, data.completed, false);
                animateCountUp(waitingEl, data.waiting, false);
                animateCountUp(avgWaitEl, data.avg_wait_minutes, String(data.avg_wait_minutes).includes("."));
            } else {
                totalEl.textContent = data.total_today;
                completedEl.textContent = data.completed;
                waitingEl.textContent = data.waiting;
                avgWaitEl.textContent = data.avg_wait_minutes;
            }
            cancelledEl.textContent = data.cancelled;
            skippedEl.textContent = data.skipped;

            // Update existing chart data without recreating chart objects
            perDoctorChart.data.labels = data.per_doctor.map((item) => item.name);
            perDoctorChart.data.datasets[0].data = data.per_doctor.map((item) => item.count);
            perDoctorChart.update();

            hourlyLoadChart.data.labels = data.hourly.map((item) => `${String(item.hour).padStart(2, "0")}:00`);
            hourlyLoadChart.data.datasets[0].data = data.hourly.map((item) => item.count);
            hourlyLoadChart.update();

            const statusLabels = Object.keys(data.status_breakdown);
            statusBreakdownChart.data.labels = statusLabels;
            statusBreakdownChart.data.datasets[0].data = statusLabels.map((k) => data.status_breakdown[k]);
            statusBreakdownChart.data.datasets[0].backgroundColor = statusLabels.map(
                (k) => statusChartColors[k] || "#64748B"
            );
            statusBreakdownChart.update();

            // Refresh live alerts strip
            const alertsStrip = document.getElementById("admin-alerts-strip");
            if (alertsStrip && Array.isArray(data.alerts)) {
                if (data.alerts.length === 0) {
                    alertsStrip.innerHTML = '<span class="small fw-semibold text-muted me-1">Alerts:</span><span class="status-badge status-completed"><i class="fa-solid fa-circle-check" aria-hidden="true"></i><span>All clear</span></span>';
                } else {
                    const chipsHtml = data.alerts.map((al) => {
                        const cls = al.level === "danger" ? "status-skipped" : "status-waiting";
                        const icon = al.level === "danger" ? "fa-circle-exclamation" : "fa-triangle-exclamation";
                        return `<span class="status-badge ${cls}"><i class="fa-solid ${icon}" aria-hidden="true"></i><span>${escapeHTML(al.message)}</span></span>`;
                    }).join("");
                    alertsStrip.innerHTML = `<span class="small fw-semibold text-muted me-1">Alerts:</span>${chipsHtml}`;
                }
            }

            if (liveDot) {
                liveDot.classList.add("blink");
                setTimeout(() => liveDot.classList.remove("blink"), 200);
            }
        } catch (err) {
            errorBanner.textContent = "Reconnecting...";
            errorBanner.classList.remove("d-none");
        }
    }

    // Also poll /api/admin/doctors every 10 seconds to update the Live Doctors tab
    const doctorsApiUrl = appEl.dataset.doctorsApiUrl;
    const liveDoctorsGrid = document.getElementById("live-doctors-grid");
    const liveTotalWaitEl = document.getElementById("live-doc-total-waiting");
    const liveBusiestEl = document.getElementById("live-doc-busiest");
    const liveOnBreakEl = document.getElementById("live-doc-on-break");

    async function pollLiveDoctors() {
        if (!doctorsApiUrl || !liveDoctorsGrid) return;
        try {
            const response = await fetch(doctorsApiUrl, { headers: { Accept: "application/json" } });
            if (!response.ok) return;
            const data = await response.json();

            if (liveTotalWaitEl) liveTotalWaitEl.textContent = data.summary.total_waiting;
            if (liveBusiestEl) liveBusiestEl.textContent = data.summary.busiest_doctor;
            if (liveOnBreakEl) liveOnBreakEl.textContent = data.summary.doctors_on_break;

            liveDoctorsGrid.innerHTML = "";
            data.doctors.forEach((doc) => {
                const col = document.createElement("div");
                col.className = "col-12 col-md-6 col-lg-4";

                const loadCls = doc.load_level === "Low"
                    ? "load-card-low"
                    : (doc.load_level === "Medium" ? "load-card-medium" : "load-card-high");
                const loadBadge = doc.load_level === "Low"
                    ? "status-completed"
                    : (doc.load_level === "Medium" ? "status-waiting" : "status-skipped");

                const breakHtml = doc.is_paused
                    ? '<div class="mb-2"><span class="status-badge status-waiting"><i class="fa-solid fa-pause" aria-hidden="true"></i><span>On break</span></span></div>'
                    : "";

                col.innerHTML = `
                    <div class="card h-100 ${loadCls}">
                        <div class="card-body">
                            <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
                                <div>
                                    <h2 class="h6 fw-bold mb-1">${escapeHTML(doc.doctor_name)}</h2>
                                    <div class="small text-muted">${escapeHTML(doc.department)} &bull; Room ${escapeHTML(doc.room_no)}</div>
                                </div>
                                <span class="status-badge ${loadBadge}">${escapeHTML(doc.load_level)}</span>
                            </div>
                            ${breakHtml}
                            <div class="small mb-2">
                                Now serving: <strong class="token-text text-primary">${escapeHTML(doc.now_serving || "None")}</strong>
                            </div>
                            <div class="small text-muted mb-2">
                                Waiting: <strong class="token-text">${doc.waiting_count}</strong> |
                                Seen: <strong class="token-text">${doc.seen_count}</strong> |
                                Skipped: <strong class="token-text">${doc.skipped_count}</strong> |
                                Cancelled: <strong class="token-text">${doc.cancelled_count}</strong>
                            </div>
                            <div class="small text-muted">
                                Done: <strong class="token-text">${doc.percent_done}%</strong> &bull;
                                Longest wait: <strong class="token-text">${doc.longest_wait_minutes} min</strong>
                            </div>
                        </div>
                    </div>
                `;
                liveDoctorsGrid.appendChild(col);
            });
        } catch (err) {
            // Keep existing cards on transient errors
        }
    }

    // Fetch on load, then every 10 seconds
    pollAdminStats();
    pollLiveDoctors();
    setInterval(() => {
        pollAdminStats();
        pollLiveDoctors();
    }, 10000);

    // Reports Card: two teal-palette charts created once and updated by range selector
    const reportApiUrl = appEl.dataset.reportApiUrl;
    const reportCsvUrl = appEl.dataset.reportCsvUrl;
    const dailyCanvas = document.getElementById("reportDailyChart");
    const deptCanvas = document.getElementById("reportDeptChart");
    if (reportApiUrl && dailyCanvas && deptCanvas) {
        const tealPalette = ["#0B7A75", "#149C95", "#5EC4BE", "#0F766E", "#2DD4BF", "#99F6E4", "#115E59"];
        const reportDailyChart = new Chart(dailyCanvas, {
            type: "line",
            data: {
                labels: [],
                datasets: [
                    {
                        label: "Visits",
                        data: [],
                        borderColor: "#0B7A75",
                        backgroundColor: "rgba(11, 122, 117, 0.18)",
                        pointBackgroundColor: "#0B7A75",
                        fill: true,
                        tension: 0.3,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: { legend: { display: false } },
                scales: {
                    x: { grid: { display: false } },
                    y: { beginAtZero: true, ticks: { precision: 0 }, grid: gridOptions },
                },
            },
        });

        const reportDeptChart = new Chart(deptCanvas, {
            type: "doughnut",
            data: {
                labels: [],
                datasets: [
                    {
                        data: [],
                        backgroundColor: tealPalette,
                        borderWidth: 0,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "62%",
                plugins: {
                    legend: { position: "bottom", labels: { boxWidth: 12, padding: 10 } },
                },
            },
        });

        async function loadReport(rangeKey) {
            try {
                const resp = await fetch(`${reportApiUrl}?range=${encodeURIComponent(rangeKey)}`, {
                    headers: { Accept: "application/json" },
                });
                if (!resp.ok) return;
                const rep = await resp.json();

                const setVal = (id, val) => {
                    const el = document.getElementById(id);
                    if (el) el.textContent = val;
                };
                setVal("report-total-visits", rep.total_visits);
                setVal("report-completed", rep.completed);
                setVal("report-cancelled", rep.cancelled);
                setVal("report-skipped", rep.skipped);
                setVal("report-avg-wait", rep.avg_wait_minutes);
                setVal("report-avg-consult", rep.avg_consult_minutes);
                setVal("report-busiest-hour", rep.busiest_hour || "—");

                const exportLink = document.getElementById("report-export-csv");
                if (exportLink && reportCsvUrl) {
                    exportLink.href = `${reportCsvUrl}?range=${encodeURIComponent(rep.range)}`;
                }

                reportDailyChart.data.labels = rep.visits_per_day.map((d) => d.date);
                reportDailyChart.data.datasets[0].data = rep.visits_per_day.map((d) => d.count);
                reportDailyChart.update();

                reportDeptChart.data.labels = rep.visits_per_department.map((d) => d.department);
                reportDeptChart.data.datasets[0].data = rep.visits_per_department.map((d) => d.count);
                reportDeptChart.data.datasets[0].backgroundColor = rep.visits_per_department.map(
                    (_, idx) => tealPalette[idx % tealPalette.length]
                );
                reportDeptChart.update();
            } catch (err) {
                // Keep previous report chart state on transient errors
            }
        }

        const rangeChips = document.getElementById("report-range-chips");
        if (rangeChips) {
            rangeChips.querySelectorAll("[data-report-range]").forEach((btn) => {
                btn.addEventListener("click", () => {
                    rangeChips.querySelectorAll("[data-report-range]").forEach((b) => b.classList.remove("active"));
                    btn.classList.add("active");
                    loadReport(btn.dataset.reportRange || "today");
                });
            });
        }
        loadReport("today");
    }
}

// Initialize and auto-dismiss flashed Bootstrap toasts after 5 seconds
function initFlashToasts() {
    if (typeof bootstrap === "undefined" || !bootstrap.Toast) return;
    document.querySelectorAll(".app-toast").forEach((toastEl) => {
        const instance = bootstrap.Toast.getOrCreateInstance(toastEl, {
            delay: 5000,
            autohide: true,
        });
        instance.show();
    });
}

// Ask for confirmation on any form or button with data-confirm="message"
function initConfirmDialogs() {
    document.addEventListener("click", (event) => {
        const trigger = event.target.closest("button[data-confirm], input[type='submit'][data-confirm]");
        if (!trigger) return;
        const message = trigger.getAttribute("data-confirm");
        if (message && !window.confirm(message)) {
            event.preventDefault();
        }
    });

    document.addEventListener("submit", (event) => {
        const form = event.target;
        const message = form.getAttribute("data-confirm");
        if (message && !window.confirm(message)) {
            event.preventDefault();
        }
    });
}

// Prevent accidental double submissions by disabling submit buttons and showing a spinner
function initDoubleSubmitProtection() {
    document.addEventListener("submit", (event) => {
        if (event.defaultPrevented) return;
        const form = event.target;
        const submitButtons = form.querySelectorAll("button[type='submit'], button:not([type]), input[type='submit']");
        submitButtons.forEach((btn) => {
            if (btn.disabled) return;
            if (!btn.dataset.originalHtml) {
                btn.dataset.originalHtml = btn.innerHTML;
            }
            btn.disabled = true;
            if (btn.tagName === "BUTTON") {
                btn.innerHTML = `<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>${btn.textContent.trim()}`;
            }
        });
    });

    // Restore buttons if the browser restores the page from bfcache (Back/Forward)
    window.addEventListener("pageshow", () => {
        document.querySelectorAll("button[data-original-html], input[data-original-html]").forEach((btn) => {
            btn.disabled = false;
            if (btn.tagName === "BUTTON") {
                btn.innerHTML = btn.dataset.originalHtml;
            }
        });
    });
}

// Cycle static demo tokens on the home page every 3 seconds
function initHeroDemoCycle() {
    const tokenEl = document.getElementById("demo-serving-token");
    if (!tokenEl) return;

    const tokens = ["A012", "A013", "B004", "C009"];
    let index = 0;

    setInterval(() => {
        index = (index + 1) % tokens.length;
        tokenEl.classList.add("demo-token-fade");
        setTimeout(() => {
            tokenEl.textContent = tokens[index];
            tokenEl.classList.remove("demo-token-fade");
        }, 200);
    }, 3000);
}

// Show/hide password toggle and demo-account quick fill chips on auth pages
function initAuthHelpers() {
    document.querySelectorAll(".toggle-password").forEach((btn) => {
        btn.addEventListener("click", () => {
            const input = document.getElementById(btn.dataset.target);
            if (!input) return;
            const isHidden = input.type === "password";
            input.type = isHidden ? "text" : "password";
            const icon = btn.querySelector("i");
            if (icon) {
                icon.className = isHidden ? "fa-solid fa-eye-slash" : "fa-solid fa-eye";
            }
            btn.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
        });
    });

    document.querySelectorAll(".demo-chip").forEach((chip) => {
        chip.addEventListener("click", () => {
            const emailInput = document.getElementById("email");
            const passwordInput = document.getElementById("password");
            if (emailInput) emailInput.value = chip.dataset.email || "";
            if (passwordInput) passwordInput.value = chip.dataset.password || "";
        });
    });
}

// Today / Tomorrow quick date buttons on the booking page
function initBookingQuickDates() {
    const dateInput = document.getElementById("date");
    const buttons = document.querySelectorAll(".quick-date-btn");
    if (!dateInput || buttons.length === 0) return;

    buttons.forEach((btn) => {
        btn.addEventListener("click", () => {
            const baseStr = btn.dataset.baseDate || dateInput.min;
            if (!baseStr) return;
            const parts = baseStr.split("-").map(Number);
            const dt = new Date(parts[0], parts[1] - 1, parts[2]);
            if (btn.dataset.quickDate === "tomorrow") {
                dt.setDate(dt.getDate() + 1);
            }
            const y = dt.getFullYear();
            const m = String(dt.getMonth() + 1).padStart(2, "0");
            const d = String(dt.getDate()).padStart(2, "0");
            dateInput.value = `${y}-${m}-${d}`;
        });
    });
}

// Doctor console: live mm:ss consultation timer (with limit warnings) and N / Space shortcut
function initDoctorConsole() {
    const primaryForm = document.getElementById("doctor-primary-form");
    const timerEl = document.getElementById("consult-timer");
    const timerWrapEl = document.getElementById("consult-timer-wrap");
    const timerStatusEl = document.getElementById("consult-timer-status");

    if (timerEl) {
        const limitMinutes = timerWrapEl ? Number(timerWrapEl.dataset.limitMinutes || 10) : 10;
        const limitSeconds = Math.max(1, limitMinutes) * 60;
        let elapsedSeconds = 0;

        setInterval(() => {
            elapsedSeconds += 1;
            const mins = String(Math.floor(elapsedSeconds / 60)).padStart(2, "0");
            const secs = String(elapsedSeconds % 60).padStart(2, "0");
            timerEl.textContent = `${mins}:${secs}`;

            if (timerWrapEl) {
                if (elapsedSeconds >= limitSeconds) {
                    timerWrapEl.classList.remove("consult-timer-warn");
                    timerWrapEl.classList.add("consult-timer-over");
                    if (timerStatusEl) timerStatusEl.textContent = "Time limit reached";
                } else if (elapsedSeconds >= limitSeconds * 0.8) {
                    timerWrapEl.classList.add("consult-timer-warn");
                    timerWrapEl.classList.remove("consult-timer-over");
                    if (timerStatusEl) timerStatusEl.textContent = "";
                }
            }
        }, 1000);
    }

    if (primaryForm) {
        document.addEventListener("keydown", (event) => {
            const activeTag = document.activeElement ? document.activeElement.tagName : "";
            if (activeTag === "INPUT" || activeTag === "TEXTAREA" || activeTag === "SELECT") {
                return;
            }
            const isN = event.key === "n" || event.key === "N";
            const isSpace = event.code === "Space" && activeTag !== "BUTTON" && activeTag !== "A";
            if (!isN && !isSpace) return;

            event.preventDefault();
            if (typeof primaryForm.requestSubmit === "function") {
                primaryForm.requestSubmit();
            } else {
                primaryForm.submit();
            }
        });
    }
}

// Admin tab hash persistence, Patients search/filter, and expandable history rows
function initAdminTabsAndPatients() {
    const tabList = document.getElementById("adminTabs");
    if (tabList && typeof bootstrap !== "undefined" && bootstrap.Tab) {
        if (window.location.hash) {
            const hashTarget = window.location.hash === "#patients" ? "#tab-patients" : window.location.hash;
            const targetBtn = tabList.querySelector(`[data-bs-target="${hashTarget}"]`);
            if (targetBtn) {
                bootstrap.Tab.getOrCreateInstance(targetBtn).show();
            }
        }
        tabList.querySelectorAll('[data-bs-toggle="pill"]').forEach((btn) => {
            btn.addEventListener("shown.bs.tab", (event) => {
                const target = event.target.getAttribute("data-bs-target");
                if (target && history.replaceState) {
                    history.replaceState(null, "", target);
                }
            });
        });
    }

    const searchInput = document.getElementById("patient-search");
    const chipContainer = document.getElementById("patient-filter-chips");
    const patientRows = document.querySelectorAll("[data-patient-row]");
    if (patientRows.length === 0) return;

    let activeBucket = "all";

    function filterPatients() {
        const query = searchInput ? searchInput.value.trim().toLowerCase() : "";
        patientRows.forEach((row) => {
            const name = row.dataset.name || "";
            const phone = row.dataset.phone || "";
            const token = row.dataset.token || "";
            const bucket = row.dataset.statusBucket || "";

            const matchesQuery = !query || name.includes(query) || phone.includes(query) || token.includes(query);
            const matchesBucket = activeBucket === "all" || bucket === activeBucket;
            const visible = matchesQuery && matchesBucket;

            row.classList.toggle("d-none", !visible);
            if (!visible && row.dataset.detailId) {
                const detailRow = document.getElementById(row.dataset.detailId);
                if (detailRow) detailRow.classList.add("d-none");
            }
        });
    }

    if (searchInput) {
        searchInput.addEventListener("input", filterPatients);
    }

    if (chipContainer) {
        chipContainer.querySelectorAll("[data-filter-bucket]").forEach((chip) => {
            chip.addEventListener("click", () => {
                chipContainer.querySelectorAll("[data-filter-bucket]").forEach((c) => c.classList.remove("active"));
                chip.classList.add("active");
                activeBucket = chip.dataset.filterBucket || "all";
                filterPatients();
            });
        });
    }

    patientRows.forEach((row) => {
        row.addEventListener("click", (event) => {
            if (event.target.closest("form, button, select, input, a")) return;
            const detailEl = document.getElementById(row.dataset.detailId || "");
            if (detailEl) {
                detailEl.classList.toggle("d-none");
            }
        });
    });
}

// Admin Add Doctor form: toggle custom specialization text input when "Other..." is picked
function initAddDoctorDepartmentToggle() {
    const specSelect = document.getElementById("doc-spec");
    const otherWrap = document.getElementById("doc-spec-other-wrap");
    const otherInput = document.getElementById("doc-spec-other");
    if (!specSelect || !otherWrap || !otherInput) return;

    function syncOtherVisibility() {
        const isOther = specSelect.value === "__other__";
        otherWrap.classList.toggle("d-none", !isOther);
        otherInput.required = isOther;
        if (!isOther) {
            otherInput.value = "";
        } else {
            otherInput.focus();
        }
    }

    specSelect.addEventListener("change", syncOtherVisibility);
    syncOtherVisibility();
}

// Programmatically show a Bootstrap toast inside the existing toast container
function showClientToast(message, category = "info") {
    const container = document.querySelector(".toast-container-custom");
    if (!container) return;

    const iconMap = {
        success: "fa-circle-check",
        danger: "fa-circle-exclamation",
        warning: "fa-triangle-exclamation",
        info: "fa-circle-info",
    };
    const toastEl = document.createElement("div");
    toastEl.className = `toast fade app-toast toast-${category}`;
    toastEl.setAttribute("role", "alert");
    toastEl.setAttribute("aria-live", "assertive");
    toastEl.setAttribute("aria-atomic", "true");
    toastEl.innerHTML = `
        <div class="d-flex align-items-center justify-content-between gap-2">
            <div class="d-flex align-items-center gap-2">
                <i class="fa-solid ${iconMap[category] || "fa-circle-info"} toast-icon"></i>
                <span>${escapeHTML(message)}</span>
            </div>
            <button type="button" class="btn-close" data-bs-dismiss="toast" aria-label="Close"></button>
        </div>
    `;
    container.appendChild(toastEl);

    if (typeof bootstrap !== "undefined" && bootstrap.Toast) {
        const instance = bootstrap.Toast.getOrCreateInstance(toastEl, {
            delay: 5000,
            autohide: true,
        });
        toastEl.addEventListener("hidden.bs.toast", () => toastEl.remove());
        instance.show();
    }
}

// Patient Dashboard: poll active Today's Token Hub cards every 5 seconds
function initPatientTokenHub() {
    const cards = document.querySelectorAll("[data-hub-ticket]");
    if (cards.length === 0) return;

    cards.forEach((card) => {
        const apiUrl = card.dataset.apiUrl;
        const roomNo = card.dataset.roomNo || "";
        const initialStatus = card.dataset.status || "";
        if (!apiUrl || TERMINAL_STATUSES.includes(initialStatus)) return;

        let prevAhead = Number(card.dataset.patientsAhead || 0);
        let hubTimerId = null;

        const badgeEl = card.querySelector(".hub-status-badge");
        const aheadEl = card.querySelector(".hub-ahead-num");
        const waitEl = card.querySelector(".hub-wait-text");
        const calledBannerEl = card.querySelector(".hub-called-banner");
        const cancelFormEl = card.querySelector(".hub-cancel-form");

        async function pollHubCard() {
            try {
                const resp = await fetch(apiUrl, { headers: { Accept: "application/json" } });
                if (!resp.ok) return;
                const data = await resp.json();

                if (badgeEl) {
                    const meta = STATUS_BADGE_META[data.status] || { cls: "status-cancelled", icon: "fa-circle-info" };
                    badgeEl.className = `status-badge hub-status-badge ${meta.cls}`;
                    badgeEl.innerHTML = `<i class="fa-solid ${meta.icon}" aria-hidden="true"></i><span>${escapeHTML(data.status)}</span>`;
                }

                if (aheadEl) {
                    const newAhead = Number(data.patients_ahead || 0);
                    aheadEl.textContent = newAhead;
                    if (newAhead < prevAhead) {
                        aheadEl.classList.add("ahead-highlight");
                        setTimeout(() => aheadEl.classList.remove("ahead-highlight"), 300);
                    }
                    prevAhead = newAhead;
                }

                if (waitEl) {
                    waitEl.textContent = `about ${data.estimated_minutes} min wait`;
                }

                const isCalled = data.status === "Called";
                card.classList.toggle("ticket-called", isCalled);
                if (calledBannerEl) {
                    calledBannerEl.classList.toggle("d-none", !isCalled);
                    if (isCalled) {
                        calledBannerEl.innerHTML = `<strong><i class="fa-solid fa-bell me-1" aria-hidden="true"></i>It's your turn, go to Room ${escapeHTML(roomNo)}</strong>`;
                    }
                }

                if (cancelFormEl && data.status !== "Waiting") {
                    cancelFormEl.classList.add("d-none");
                }

                card.dataset.status = data.status;
                if (TERMINAL_STATUSES.includes(data.status) && hubTimerId !== null) {
                    clearInterval(hubTimerId);
                }
            } catch (err) {
                // Ignore transient errors and retry cleanly on the next cycle
            }
        }

        hubTimerId = setInterval(pollHubCard, 5000);
    });
}

// Patient Dashboard: Today / Past / All filter chips for My Appointments
function initPatientHistoryFilters() {
    const chipWrap = document.getElementById("patient-history-chips");
    const items = document.querySelectorAll("[data-history-item]");
    if (!chipWrap || items.length === 0) return;

    const todayStr = chipWrap.dataset.today || "";
    const emptyNote = document.getElementById("history-empty-filter");

    function applyFilter(mode) {
        let visibleCount = 0;
        items.forEach((item) => {
            const itemDate = item.dataset.date || "";
            let show = true;
            if (mode === "today") {
                show = itemDate === todayStr;
            } else if (mode === "past") {
                show = itemDate < todayStr;
            }
            item.classList.toggle("d-none", !show);
            if (show) visibleCount += 1;
        });
        if (emptyNote) {
            emptyNote.classList.toggle("d-none", visibleCount > 0);
        }
    }

    chipWrap.querySelectorAll("[data-history-filter]").forEach((btn) => {
        btn.addEventListener("click", () => {
            chipWrap.querySelectorAll("[data-history-filter]").forEach((b) => b.classList.remove("active"));
            btn.classList.add("active");
            applyFilter(btn.dataset.historyFilter || "all");
        });
    });
}

// Patient Dashboard: poll /api/my/requests every 10s for Assigned / Rejected notifications
function initPatientRequestNotifications() {
    const panel = document.getElementById("my-requests-panel");
    if (!panel) return;

    const apiUrl = panel.dataset.apiUrl;
    if (!apiUrl) return;

    const knownStatuses = {};
    panel.querySelectorAll("[data-request-id]").forEach((el) => {
        knownStatuses[el.dataset.requestId] = el.dataset.requestStatus || "";
    });

    async function pollMyRequests() {
        try {
            const resp = await fetch(apiUrl, { headers: { Accept: "application/json" } });
            if (!resp.ok) return;
            const data = await resp.json();
            const requests = Array.isArray(data.requests) ? data.requests : [];

            requests.forEach((req) => {
                const key = String(req.id);
                const prevStatus = knownStatuses[key];
                if (prevStatus === "Pending" && req.status === "Assigned") {
                    const msg = req.token
                        ? `A doctor has been assigned: token ${req.token}`
                        : "A doctor has been assigned";
                    showClientToast(msg, "success");
                } else if (prevStatus === "Pending" && req.status === "Rejected") {
                    const note = req.admin_note ? `: ${req.admin_note}` : "";
                    showClientToast(`Your request was not approved${note}`, "danger");
                }
                knownStatuses[key] = req.status;
            });
        } catch (err) {
            // Silently retry on next 10s interval
        }
    }

    setInterval(pollMyRequests, 10000);
}

// Admin Doctors Edit toggle, Users search/role filter, and Activity action filter
function initAdminManagementHelpers() {
    document.querySelectorAll(".btn-edit-doctor").forEach((btn) => {
        btn.addEventListener("click", () => {
            const row = document.getElementById(btn.dataset.target || "");
            if (row) row.classList.toggle("d-none");
        });
    });

    const userSearch = document.getElementById("user-search");
    const roleChips = document.getElementById("user-role-chips");
    const userRows = document.querySelectorAll("[data-user-row]");
    if (userRows.length > 0) {
        let activeRole = "all";

        function filterUsers() {
            const q = userSearch ? userSearch.value.trim().toLowerCase() : "";
            userRows.forEach((row) => {
                const name = row.dataset.name || "";
                const email = row.dataset.email || "";
                const phone = row.dataset.phone || "";
                const role = row.dataset.role || "";
                const matchesQuery = !q || name.includes(q) || email.includes(q) || phone.includes(q);
                const matchesRole = activeRole === "all" || role === activeRole;
                row.classList.toggle("d-none", !(matchesQuery && matchesRole));
            });
        }

        if (userSearch) {
            userSearch.addEventListener("input", filterUsers);
        }
        if (roleChips) {
            roleChips.querySelectorAll("[data-user-role]").forEach((chip) => {
                chip.addEventListener("click", () => {
                    roleChips.querySelectorAll("[data-user-role]").forEach((c) => c.classList.remove("active"));
                    chip.classList.add("active");
                    activeRole = chip.dataset.userRole || "all";
                    filterUsers();
                });
            });
        }
    }

    const actSelect = document.getElementById("activity-action-filter");
    const actRows = document.querySelectorAll("[data-activity-row]");
    if (actSelect && actRows.length > 0) {
        actSelect.addEventListener("change", () => {
            const chosen = actSelect.value || "all";
            actRows.forEach((row) => {
                const match = chosen === "all" || row.dataset.action === chosen;
                row.classList.toggle("d-none", !match);
            });
        });
    }

    document.querySelectorAll(".btn-toggle-override").forEach((btn) => {
        btn.addEventListener("click", () => {
            const targetForm = document.getElementById(btn.dataset.target || "");
            const siblingForm = document.getElementById(btn.dataset.sibling || "");
            if (siblingForm) siblingForm.classList.add("d-none");
            if (targetForm) {
                const willShow = targetForm.classList.contains("d-none");
                targetForm.classList.toggle("d-none", !willShow);
                if (willShow) {
                    const ta = targetForm.querySelector("textarea[name='reason']");
                    if (ta) ta.focus();
                }
            }
        });
    });
}

document.addEventListener("DOMContentLoaded", () => {
    initFlashToasts();
    initConfirmDialogs();
    initDoubleSubmitProtection();
    initHeroDemoCycle();
    initAuthHelpers();
    initBookingQuickDates();
    initLiveQueuePage();
    initAppointmentTracker();
    initPatientTokenHub();
    initPatientHistoryFilters();
    initPatientRequestNotifications();
    initDoctorConsole();
    initAdminDashboard();
    initAdminTabsAndPatients();
    initAddDoctorDepartmentToggle();
    initAdminManagementHelpers();
});
