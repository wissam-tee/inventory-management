<template>
  <div class="restocking">
    <div class="page-header">
      <h2>{{ t('restocking.title') }}</h2>
      <p>{{ t('restocking.description') }}</p>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <!-- Success banner (inline, dismissible) -->
      <div v-if="lastOrder" class="success-banner">
        <div class="success-banner-content">
          <div class="success-banner-title">{{ t('restocking.orderPlaced') }}</div>
          <div class="success-banner-summary">
            {{ t('restocking.orderSummary', {
              orderNumber: lastOrder.order_number,
              total: formatCurrency(lastOrder.total_value, currentCurrency),
              date: formatDate(lastOrder.expected_delivery)
            }) }}
          </div>
          <div class="success-banner-link">{{ t('restocking.viewInOrders') }}</div>
        </div>
        <button class="success-banner-dismiss" @click="lastOrder = null" :aria-label="t('restocking.viewInOrders')">×</button>
      </div>

      <!-- Budget slider -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.budget') }}</h3>
        </div>
        <div class="budget-controls">
          <div class="budget-value">{{ formatCurrency(budget, currentCurrency) }}</div>
          <input
            type="range"
            class="budget-slider"
            v-model.number="budget"
            min="0"
            :max="sliderMax"
            :step="sliderStep"
          >
          <p class="budget-help">{{ t('restocking.budgetHelp') }}</p>
        </div>
      </div>

      <!-- Recommendations table -->
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('restocking.recommendations') }}</h3>
        </div>

        <div v-if="sortedRecs.length === 0" class="empty-state">
          {{ t('restocking.noRecommendations') }}
        </div>
        <div v-else class="table-container">
          <table>
            <thead>
              <tr>
                <th class="col-check">
                  <input
                    type="checkbox"
                    :checked="allSelected"
                    @change="toggleSelectAll"
                    :aria-label="t('restocking.selected')"
                  >
                </th>
                <th>{{ t('restocking.table.product') }}</th>
                <th>{{ t('restocking.table.sku') }}</th>
                <th>{{ t('restocking.table.trend') }}</th>
                <th>{{ t('restocking.table.demand') }}</th>
                <th>{{ t('restocking.table.recommendedQty') }}</th>
                <th>{{ t('restocking.table.unitCost') }}</th>
                <th>{{ t('restocking.table.lineCost') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in sortedRecs" :key="item.id">
                <td class="col-check">
                  <input
                    type="checkbox"
                    :checked="selectedSkus.has(item.item_sku)"
                    @change="toggleSku(item.item_sku)"
                  >
                </td>
                <td>{{ item.item_name }}</td>
                <td><strong>{{ item.item_sku }}</strong></td>
                <td>
                  <span :class="['badge', item.trend]">
                    {{ t(`trends.${item.trend}`) }}
                  </span>
                </td>
                <td>{{ item.current_demand }} → {{ item.forecasted_demand }}</td>
                <td>{{ item.recommended_qty }}</td>
                <td>{{ formatCurrency(item.unit_cost, currentCurrency) }}</td>
                <td><strong>{{ formatCurrency(item.estimated_cost, currentCurrency) }}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Live selection meter + place order -->
      <div class="card">
        <div class="meter-grid">
          <div class="meter-item">
            <div class="meter-label">{{ t('restocking.selected') }}</div>
            <div class="meter-value">
              {{ t('restocking.itemsSelected', { count: selectedSkus.size, total: sortedRecs.length }) }}
            </div>
          </div>
          <div class="meter-item">
            <div class="meter-label">{{ t('restocking.totalCost') }}</div>
            <div class="meter-value">{{ formatCurrency(totalCost, currentCurrency) }}</div>
          </div>
          <div class="meter-item">
            <div class="meter-label">{{ t('restocking.remaining') }}</div>
            <div class="meter-value" :class="{ danger: overBudget }">
              {{ formatCurrency(remaining, currentCurrency) }}
            </div>
          </div>
        </div>

        <div v-if="overBudget" class="over-budget-warning">
          {{ t('restocking.overBudget') }}
        </div>

        <button
          class="btn-primary"
          :disabled="selectedSkus.size === 0 || overBudget || submitting"
          @click="placeOrder"
        >
          {{ submitting ? t('restocking.placing') : t('restocking.placeOrder') }}
        </button>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, computed, onMounted, watch } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'
import { formatCurrency } from '../utils/currency'

export default {
  name: 'Restocking',
  setup() {
    const { t, currentCurrency, currentLocale } = useI18n()

    // Restocking only reacts to warehouse/category (no time period or order
    // status dimension for demand-based recommendations).
    const { selectedLocation, selectedCategory } = useFilters()

    const recommendations = ref([])
    const budget = ref(0)
    const sliderMax = ref(1000)
    const sliderStep = ref(100)
    const selectedSkus = ref(new Set())
    const loading = ref(true)
    const error = ref(null)
    const submitting = ref(false)
    const lastOrder = ref(null)
    // Tracks whether the initial load has completed, so filter-triggered
    // reloads know to preserve the user's budget instead of resetting it.
    const hasLoaded = ref(false)

    // Sort increasing-trend items first (most urgent to restock), then by
    // estimated cost descending so the greedy fill favors higher-impact items.
    const sortedRecs = computed(() => {
      return [...recommendations.value].sort((a, b) => {
        if (a.trend === 'increasing' && b.trend !== 'increasing') return -1
        if (b.trend === 'increasing' && a.trend !== 'increasing') return 1
        return b.estimated_cost - a.estimated_cost
      })
    })

    const totalCost = computed(() => {
      return sortedRecs.value
        .filter(item => selectedSkus.value.has(item.item_sku))
        .reduce((sum, item) => sum + item.estimated_cost, 0)
    })

    const remaining = computed(() => budget.value - totalCost.value)
    const overBudget = computed(() => totalCost.value > budget.value)

    const allSelected = computed(() => {
      return sortedRecs.value.length > 0 && selectedSkus.value.size === sortedRecs.value.length
    })

    // Greedy auto-fill: walk the pre-sorted recommendations (increasing trend
    // first, then highest cost) and keep adding items while the running total
    // still fits inside the budget. This gives a sensible default selection;
    // users can still toggle individual rows afterward to override it, until
    // the budget changes again and the greedy fill re-runs.
    const autoFill = () => {
      const next = new Set()
      let runningTotal = 0
      for (const item of sortedRecs.value) {
        if (runningTotal + item.estimated_cost <= budget.value) {
          next.add(item.item_sku)
          runningTotal += item.estimated_cost
        }
      }
      selectedSkus.value = next
    }

    watch(budget, autoFill)

    const toggleSku = (sku) => {
      // Rebuild the Set immutably so Vue's reactivity picks up the change
      const next = new Set(selectedSkus.value)
      if (next.has(sku)) {
        next.delete(sku)
      } else {
        next.add(sku)
      }
      selectedSkus.value = next
    }

    const toggleSelectAll = () => {
      if (allSelected.value) {
        selectedSkus.value = new Set()
      } else {
        selectedSkus.value = new Set(sortedRecs.value.map(item => item.item_sku))
      }
    }

    const loadRecommendations = async () => {
      try {
        loading.value = true
        error.value = null
        recommendations.value = await api.getRestockingRecommendations({
          warehouse: selectedLocation.value,
          category: selectedCategory.value
        })

        const total = recommendations.value.reduce((sum, item) => sum + item.estimated_cost, 0)
        // Round the slider max up to a clean step so the handle has headroom
        // above the full-selection cost.
        const rawMax = total > 0 ? total * 1.1 : 1000
        sliderMax.value = Math.ceil(rawMax / 100) * 100
        sliderStep.value = Math.max(100, Math.round(sliderMax.value / 50 / 100) * 100)

        if (!hasLoaded.value) {
          // First load: no user-chosen budget exists yet, so default to ~50%
          // of the slider range.
          budget.value = Math.round((sliderMax.value / 2) / sliderStep.value) * sliderStep.value
          hasLoaded.value = true
        } else {
          // Filter-triggered reload: keep the user's chosen budget, just
          // clamp it into the new [0, sliderMax] range for this candidate set.
          budget.value = Math.min(Math.max(budget.value, 0), sliderMax.value)
        }

        autoFill()
      } catch (err) {
        error.value = 'Failed to load restocking recommendations: ' + err.message
      } finally {
        loading.value = false
      }
    }

    // Reload recommendations whenever the shared warehouse/category filters
    // change; time period and order status don't apply to restocking.
    watch([selectedLocation, selectedCategory], () => loadRecommendations())

    const placeOrder = async () => {
      submitting.value = true
      error.value = null
      try {
        const items = sortedRecs.value
          .filter(item => selectedSkus.value.has(item.item_sku))
          .map(item => ({ sku: item.item_sku, quantity: item.recommended_qty }))

        lastOrder.value = await api.createOrder({ items })
        selectedSkus.value = new Set()
        await loadRecommendations()
      } catch (err) {
        error.value = 'Failed to place order: ' + err.message
      } finally {
        submitting.value = false
      }
    }

    const formatDate = (dateString) => {
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
      return new Date(dateString).toLocaleDateString(locale, {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      })
    }

    onMounted(loadRecommendations)

    return {
      t,
      currentCurrency,
      recommendations,
      sortedRecs,
      budget,
      sliderMax,
      sliderStep,
      selectedSkus,
      loading,
      error,
      submitting,
      lastOrder,
      totalCost,
      remaining,
      overBudget,
      allSelected,
      toggleSku,
      toggleSelectAll,
      placeOrder,
      formatCurrency,
      formatDate
    }
  }
}
</script>

<style scoped>
.budget-controls {
  padding: 0.5rem 0 0.25rem;
}

.budget-value {
  font-size: 1.75rem;
  font-weight: 700;
  color: #0f172a;
  margin-bottom: 0.75rem;
}

.budget-slider {
  width: 100%;
  height: 6px;
  border-radius: 999px;
  background: #e2e8f0;
  outline: none;
  appearance: none;
  -webkit-appearance: none;
  cursor: pointer;
}

.budget-slider::-webkit-slider-thumb {
  appearance: none;
  -webkit-appearance: none;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #3b82f6;
  border: 3px solid white;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.3);
  cursor: pointer;
}

.budget-slider::-webkit-slider-runnable-track {
  height: 6px;
  border-radius: 999px;
  background: #e2e8f0;
}

.budget-slider::-moz-range-thumb {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #3b82f6;
  border: 3px solid white;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.3);
  cursor: pointer;
}

.budget-slider::-moz-range-track {
  height: 6px;
  border-radius: 999px;
  background: #e2e8f0;
}

.budget-help {
  margin-top: 0.75rem;
  font-size: 0.875rem;
  color: #64748b;
}

.col-check {
  width: 40px;
  text-align: center;
}

.empty-state {
  padding: 2.5rem;
  text-align: center;
  color: #64748b;
  font-size: 0.938rem;
}

.meter-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 1.25rem;
  margin-bottom: 1.25rem;
}

.meter-item {
  padding: 0.75rem 1rem;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.meter-label {
  font-size: 0.75rem;
  font-weight: 600;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-bottom: 0.375rem;
}

.meter-value {
  font-size: 1.375rem;
  font-weight: 700;
  color: #0f172a;
}

.meter-value.danger {
  color: #dc2626;
}

.over-budget-warning {
  background: #fef2f2;
  border: 1px solid #fecaca;
  color: #991b1b;
  padding: 0.75rem 1rem;
  border-radius: 8px;
  margin-bottom: 1rem;
  font-size: 0.875rem;
  font-weight: 500;
}

.btn-primary {
  background: #3b82f6;
  color: white;
  border: none;
  padding: 0.75rem 1.5rem;
  border-radius: 8px;
  font-size: 0.938rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.2s ease;
}

.btn-primary:hover:not(:disabled) {
  background: #2563eb;
}

.btn-primary:disabled {
  background: #cbd5e1;
  cursor: not-allowed;
}

.success-banner {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 1rem;
  background: #d1fae5;
  border: 1px solid #10b981;
  color: #065f46;
  padding: 1rem 1.25rem;
  border-radius: 10px;
  margin-bottom: 1.25rem;
}

.success-banner-title {
  font-weight: 700;
  font-size: 1rem;
  margin-bottom: 0.25rem;
}

.success-banner-summary {
  font-size: 0.875rem;
  margin-bottom: 0.25rem;
}

.success-banner-link {
  font-size: 0.813rem;
  font-weight: 500;
}

.success-banner-dismiss {
  background: none;
  border: none;
  color: #065f46;
  font-size: 1.25rem;
  line-height: 1;
  cursor: pointer;
  padding: 0.125rem 0.375rem;
  border-radius: 4px;
}

.success-banner-dismiss:hover {
  background: rgba(6, 95, 70, 0.1);
}
</style>
