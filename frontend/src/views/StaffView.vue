<template>
  <div class="staff-view">
    <div class="staff-header">
      <h1>Staff Overview</h1>
      <div class="controls">
        <button @click="fetchData" :disabled="loading" class="btn-refresh">
          {{ loading ? "Loading..." : "Refresh" }}
        </button>
        <a href="#/desk" class="btn-back">← Back to Desk</a>
      </div>
    </div>

    <div v-if="error" class="error-message">
      {{ error }}
    </div>

    <div v-if="!error" class="staff-content">
      <!-- Handoffs -->
      <section class="data-section">
        <h2>Handoff Requests</h2>
        <div v-if="data.handoffs.length === 0" class="empty-state">No handoff requests</div>
        <table v-else>
          <thead>
            <tr>
              <th>ID</th>
              <th>Reason</th>
              <th>Excerpt</th>
              <th>Created</th>
              <th>Status</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="handoff in data.handoffs" :key="handoff.id">
              <td class="mono">{{ handoff.id }}</td>
              <td>{{ handoff.reason }}</td>
              <td class="excerpt">{{ handoff.transcript_excerpt }}</td>
              <td>{{ formatDate(handoff.created_at) }}</td>
              <td>
                <span class="status-badge" :class="handoff.status">{{ handoff.status }}</span>
              </td>
              <td>
                <button
                  v-if="handoff.status === 'open'"
                  @click="resolveHandoff(handoff.id)"
                  class="btn-resolve"
                >
                  Resolve
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- Today's Appointments -->
      <section class="data-section">
        <h2>Today's Assistant Bookings</h2>
        <div v-if="data.appointments_today.length === 0" class="empty-state">
          No assistant bookings today
        </div>
        <table v-else>
          <thead>
            <tr>
              <th>Ref</th>
              <th>Patient</th>
              <th>Phone (last 4)</th>
              <th>Doctor</th>
              <th>Time</th>
              <th>Service</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="apt in data.appointments_today" :key="apt.ref">
              <td class="mono">{{ apt.ref }}</td>
              <td>{{ apt.patient_name }}</td>
              <td class="mono">****{{ apt.phone_last4 }}</td>
              <td>{{ apt.doctor_name }}</td>
              <td>{{ formatTime(apt.start_time) }}</td>
              <td>{{ apt.service_name }}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <!-- Names to Review -->
      <section class="data-section">
        <h2>Names to Review</h2>
        <div v-if="data.names_to_review.length === 0" class="empty-state">
          No names pending review
        </div>
        <table v-else>
          <thead>
            <tr>
              <th>Patient ID</th>
              <th>Name</th>
              <th>Phone (last 4)</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="name in data.names_to_review" :key="name.patient_id">
              <td class="mono">{{ name.patient_id }}</td>
              <td>{{ name.name }}</td>
              <td class="mono">****{{ name.phone_last4 }}</td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from "vue";

interface Handoff {
  id: string;
  reason: string;
  transcript_excerpt: string;
  created_at: string;
  status: string;
}

interface Appointment {
  ref: string;
  patient_name: string;
  phone_last4: string;
  doctor_name: string;
  start_time: string;
  service_name: string;
}

interface NameToReview {
  patient_id: string;
  name: string;
  phone_last4: string;
}

interface StaffOverview {
  handoffs: Handoff[];
  appointments_today: Appointment[];
  names_to_review: NameToReview[];
}

const loading = ref(false);
const error = ref("");
const data = ref<StaffOverview>({
  handoffs: [],
  appointments_today: [],
  names_to_review: [],
});

async function fetchData() {
  loading.value = true;
  error.value = "";

  try {
    const response = await fetch("/api/staff/overview");
    if (!response.ok) {
      if (response.status === 404) {
        throw new Error("Staff API not yet implemented (backend route missing)");
      }
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }
    data.value = await response.json();
  } catch (err: any) {
    error.value = err.message || "Failed to load staff overview";
    console.error("Staff overview fetch error:", err);
  } finally {
    loading.value = false;
  }
}

function formatDate(isoString: string): string {
  const date = new Date(isoString);
  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatTime(isoString: string): string {
  const date = new Date(isoString);
  return date.toLocaleTimeString("en-US", {
    hour: "2-digit",
    minute: "2-digit",
  });
}

async function resolveHandoff(handoffId: string) {
  try {
    const response = await fetch(`/api/staff/handoffs/${handoffId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: "resolved" }),
    });

    if (!response.ok) {
      throw new Error(`Failed to resolve handoff: ${response.statusText}`);
    }

    // Refresh data to show updated status
    await fetchData();
  } catch (err: any) {
    error.value = err.message || "Failed to resolve handoff";
    console.error("Resolve handoff error:", err);
  }
}

onMounted(() => {
  fetchData();
});
</script>

<style scoped>
.staff-view {
  min-height: 100vh;
  background: #f9fafb;
  padding: 2rem;
}

.staff-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 2rem;
}

.staff-header h1 {
  margin: 0;
  font-size: 2rem;
  color: #1e293b;
}

.controls {
  display: flex;
  gap: 1rem;
}

.btn-refresh,
.btn-back {
  padding: 0.5rem 1rem;
  border-radius: 4px;
  font-size: 0.875rem;
  text-decoration: none;
  cursor: pointer;
}

.btn-refresh {
  background: #3b82f6;
  color: white;
  border: none;
}

.btn-refresh:hover:not(:disabled) {
  background: #2563eb;
}

.btn-refresh:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.btn-back {
  background: #f1f5f9;
  color: #475569;
  display: inline-block;
}

.btn-back:hover {
  background: #e2e8f0;
}

.btn-resolve {
  padding: 0.4rem 0.8rem;
  font-size: 0.875rem;
  background: #10b981;
  color: white;
  border: none;
  border-radius: 4px;
  cursor: pointer;
  transition: background 0.2s;
}

.btn-resolve:hover {
  background: #059669;
}

.error-message {
  background: #fee2e2;
  color: #991b1b;
  padding: 1rem;
  border-radius: 8px;
  border: 1px solid #fecaca;
}

.staff-content {
  display: flex;
  flex-direction: column;
  gap: 2rem;
}

.data-section {
  background: white;
  border-radius: 8px;
  padding: 1.5rem;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
}

.data-section h2 {
  margin: 0 0 1rem 0;
  font-size: 1.25rem;
  color: #1e293b;
}

.empty-state {
  text-align: center;
  color: #999;
  padding: 2rem;
  font-size: 0.875rem;
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.875rem;
}

thead {
  background: #f8fafc;
}

th {
  text-align: left;
  padding: 0.75rem;
  color: #64748b;
  font-weight: 600;
  border-bottom: 2px solid #e2e8f0;
}

td {
  padding: 0.75rem;
  border-bottom: 1px solid #f1f5f9;
  color: #475569;
}

tr:hover {
  background: #fafafa;
}

.mono {
  font-family: monospace;
}

.excerpt {
  max-width: 300px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.status-badge {
  padding: 0.25rem 0.5rem;
  border-radius: 4px;
  font-size: 0.75rem;
  font-weight: 500;
}

.status-badge.pending {
  background: #fef3c7;
  color: #92400e;
}

.status-badge.handled {
  background: #d1fae5;
  color: #065f46;
}
</style>
