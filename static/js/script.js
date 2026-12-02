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
    const nowServingEl = document.getElementById("now-serving-token");
    const myTokenEl = document.getElementById("my-token");
    const myPositionEl = document.getElementById("my-position");
    const myWaitEl = document.getElementById("my-wait");
    const waitingCountEl = document.getElementById("waiting-count");
    const queueListEl = document.getElementById("queue-list");
    const lastUpdatedEl = document.getElementById("last-updated");

    async function pollQueue() {
        try {
            const response = await fetch(apiUrl, { headers: { Accept: "application/json" } });
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }
            const data = await response.json();

            // Hide reconnecting banner once fetch succeeds
            errorBanner.classList.add("d-none");

            // Update Now Serving banner and waiting count
            nowServingEl.textContent = data.now_serving || "No one yet";
            waitingCountEl.textContent = `${data.waiting_count} waiting`;

            // Find the patient's active appointment token (or any matching token)
            const myActiveItem = data.queue.find(
                (item) => item.is_mine && ACTIVE_STATUSES.includes(item.status)
            );
            const myAnyItem = myActiveItem || data.queue.find((item) => item.is_mine);

            myTokenEl.textContent = myAnyItem ? myAnyItem.token : "--";
            myPositionEl.textContent = data.my_position !== null ? `#${data.my_position}` : "--";
            myWaitEl.textContent = data.my_wait_minutes !== null ? `${data.my_wait_minutes} mins` : "--";

            // Render the queue list without exposing any other patient's name
            queueListEl.innerHTML = "";
            if (data.queue.length === 0) {
                const emptyLi = document.createElement("li");
                emptyLi.className = "list-group-item text-muted text-center py-3";
                emptyLi.textContent = "No appointments in the queue for this date yet.";
                queueListEl.appendChild(emptyLi);
            } else {
                data.queue.forEach((item) => {
                    const li = document.createElement("li");
                    li.className = "list-group-item d-flex justify-content-between align-items-center";
                    if (item.is_mine) {
                        li.classList.add("list-group-item-primary", "fw-semibold");
                    }

                    const leftWrap = document.createElement("div");
                    leftWrap.className = "d-flex align-items-center gap-2";

                    const tokenSpan = document.createElement("span");
                    tokenSpan.className = "fs-5 fw-bold";
                    tokenSpan.textContent = item.token;
                    leftWrap.appendChild(tokenSpan);

                    if (item.is_mine) {
                        const youBadge = document.createElement("span");
                        youBadge.className = "badge bg-dark";
                        youBadge.textContent = "You";
                        leftWrap.appendChild(youBadge);
                    }

                    const statusBadge = document.createElement("span");
                    statusBadge.className = getBadgeClasses(item.status);
                    statusBadge.textContent = item.status;

                    li.appendChild(leftWrap);
                    li.appendChild(statusBadge);
                    queueListEl.appendChild(li);
                });
            }

            lastUpdatedEl.textContent = `Last updated: ${formatTimeNow()}`;
        } catch (err) {
            // Show quiet error banner and keep polling every 5 seconds
            errorBanner.textContent = "Reconnecting...";
            errorBanner.classList.remove("d-none");
        }
    }

    // Fetch immediately on load, then every 5 seconds
    pollQueue();
    setInterval(pollQueue, 5000);
}

// Initialize polling on the /appointment/<id> confirmation page
function initAppointmentTracker() {
    const tracker = document.getElementById("appointment-tracker");
    if (!tracker) return;

    const apiUrl = tracker.dataset.apiUrl;
    const roomNo = tracker.dataset.roomNo;
    const initialStatus = tracker.dataset.status;

    // If the appointment is already finished/cancelled/skipped, no need to poll
    if (TERMINAL_STATUSES.includes(initialStatus)) return;

    const statusBadgeEl = document.getElementById("appt-status-badge");
    const patientsAheadEl = document.getElementById("appt-patients-ahead");
    const estimatedWaitEl = document.getElementById("appt-estimated-wait");
    const nowServingEl = document.getElementById("appt-now-serving");
    const calledAlertEl = document.getElementById("called-alert");

    let timerId = null;

    async function pollStatus() {
        try {
            const response = await fetch(apiUrl, { headers: { Accept: "application/json" } });
            if (!response.ok) return;
            const data = await response.json();

            statusBadgeEl.className = getBadgeClasses(data.status, "fs-6");
            statusBadgeEl.textContent = data.status;
            patientsAheadEl.textContent = data.patients_ahead;
            estimatedWaitEl.textContent = `${data.estimated_minutes} minutes`;
            nowServingEl.textContent = data.now_serving || "No one yet";

            if (data.status === "Called") {
                calledAlertEl.textContent = `Your turn! Please go to Room ${roomNo}.`;
                calledAlertEl.classList.remove("d-none");
            } else {
                calledAlertEl.classList.add("d-none");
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

document.addEventListener("DOMContentLoaded", () => {
    initLiveQueuePage();
    initAppointmentTracker();
});
