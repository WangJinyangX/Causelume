package io.causelume;

import java.math.BigDecimal;
import java.time.Duration;
import java.time.Instant;
import java.time.OffsetDateTime;
import java.time.format.DateTimeParseException;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import tools.jackson.databind.JsonNode;

/** Compare observed changes only. Ticket recovery is a separate human decision. */
record EvidenceComparison(Map<String,Object> before, Map<String,Object> after, boolean comparable,
                          List<String> reasons, Map<String,BigDecimal> deltas) {
    private static final Set<String> SIGNALS = Set.of("min_up","requests","errors","mean_seconds");

    static EvidenceComparison compare(Map<String,Object> before, Map<String,Object> after,
                                      Map<String,Object> firstBinding, Map<String,Object> secondBinding) {
        var reasons = new ArrayList<String>();
        var deltas = new LinkedHashMap<String,BigDecimal>();
        var first = inspect(before,firstBinding,reasons);
        var second = inspect(after,secondBinding,reasons);
        if (first != null && second != null) {
            for (String field : List.of("sourceId","serviceLabel","environment","teamLabel")) {
                if (!Objects.equals(firstBinding.get(field),secondBinding.get(field))) {
                    reasons.add("两次调查的数据源、服务、环境或团队范围不同");
                    break;
                }
            }
            if (first.snapshot.equals(second.snapshot)) reasons.add("两次调查引用同一快照");
            if (first.end.isAfter(second.start)) reasons.add("实际窗口重叠或顺序相反");
            if (!Duration.between(first.start,first.end).equals(Duration.between(second.start,second.end)))
                reasons.add("实际窗口长度不同");
            if (!first.origin.equals(second.origin)) reasons.add("登记的观测端点已变化");
            if (!first.queries.equals(second.queries)) reasons.add("查询口径不同");
            if (reasons.isEmpty()) {
                first.values.forEach((name,value) -> deltas.put(name,second.values.get(name).subtract(value)));
            }
        }
        return new EvidenceComparison(before,after,reasons.isEmpty(),reasons,deltas);
    }

    private record Window(Instant start, Instant end, String snapshot, String origin,
                          Map<String,String> queries, Map<String,BigDecimal> values) {}

    private static Window inspect(Map<String,Object> task, Map<String,Object> binding, List<String> reasons) {
        var result = (JsonNode)task.get("result");
        String prefix = "调查 #" + task.get("id") + " ";
        if ("checkout-demo".equals(binding.get("sourceId"))) {
            reasons.add(prefix + "为近期快照，没有独立的历史窗口");
            return null;
        }
        if (result == null || result.path("snapshotId").asString("").isBlank()
                || !task.get("id").toString().equals(result.path("taskId").asString(""))
                || !result.path("sourceId").asString("").equals(binding.get("sourceId"))
                || !result.path("service").asString("").equals(binding.get("serviceLabel"))
                || !result.path("environment").asString("").equals(binding.get("environment"))
                || !Objects.equals(result.path("team").asString(null),binding.get("teamLabel"))) {
            reasons.add(prefix + "缺少快照或来源与任务绑定不一致");
            return null;
        }
        var origin = result.path("sourceFingerprint").asString("");
        if (origin.isBlank()) {
            reasons.add(prefix + "缺少观测端点标识");
            return null;
        }
        var range = result.path("effectiveRange");
        var views = result.path("observations");
        var queries = new LinkedHashMap<String,String>();
        Instant start, end;
        try {
            start = Instant.parse(range.path("start").asString(""));
            end = Instant.parse(range.path("end").asString(""));
            // The database stores microseconds. Both collectors freeze millisecond boundaries.
            if (!start.isBefore(end) || end.isAfter(Instant.parse(result.path("sampledAt").asString("")))
                    || !matches(range,result) || !range.equals(result.path("requestedRange"))
                    || !bound(binding,"windowStart",start) || !bound(binding,"windowEnd",end)) {
                reasons.add(prefix + "实际窗口无效、尚未结束或与申请范围不符");
                return null;
            }
        } catch (DateTimeParseException ex) {
            reasons.add(prefix + "缺少有效采样时间或实际窗口");
            return null;
        }
        if (!"complete".equals(result.path("completeness").asString(""))
                || !"prometheus".equals(views.path("metrics").path("source").asString(""))
                || !"loki".equals(views.path("logs").path("source").asString(""))
                || views.has("traces") && !"skywalking".equals(views.path("traces").path("source").asString(""))) {
            reasons.add(prefix + "证据不完整，请核对空样本、来源错误、截断或缺失信号");
            return null;
        }
        for (var view : views) {
            String query = view.path("query").asString("");
            if (!matches(range,view) || query.isBlank() || !"ok".equals(view.path("status").asString(""))
                    || !"complete".equals(view.path("completeness").asString(""))
                    || view.path("truncated").asBoolean(true) || view.path("windowPending").asBoolean(true)
                    || !view.path("samples").isArray() || view.path("samples").isEmpty()) {
                reasons.add(prefix + "来源采样不足或窗口不一致");
                return null;
            }
            queries.put(view.path("source").asString(""),query);
        }
        var values = new LinkedHashMap<String,BigDecimal>();
        for (var sample : views.path("metrics").path("samples")) {
            var value = sample.path("value");
            if (!value.isNumber() || value.decimalValue().signum() < 0
                    || values.put(sample.path("signal").asString(""),value.decimalValue()) != null) {
                reasons.add(prefix + "指标无效或重复");
                return null;
            }
        }
        if (!values.keySet().equals(SIGNALS) || values.get("requests").signum() == 0
                || !views.path("metrics").path("missingSignals").isEmpty()) {
            reasons.add(prefix + "缺少指标或窗口内没有请求");
            return null;
        }
        return new Window(start,end,result.path("snapshotId").asString(),origin,queries,values);
    }

    private static boolean matches(JsonNode range, JsonNode view) {
        return range.path("start").equals(view.path("windowStart")) && range.path("end").equals(view.path("windowEnd"));
    }

    private static boolean bound(Map<String,Object> binding,String key,Instant value) {
        return binding.get(key) instanceof OffsetDateTime time && time.toInstant().truncatedTo(ChronoUnit.MILLIS).equals(value);
    }
}
