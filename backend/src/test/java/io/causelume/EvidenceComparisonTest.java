package io.causelume;

import static org.junit.jupiter.api.Assertions.*;

import java.math.BigDecimal;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.HashMap;
import java.util.Map;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.node.ObjectNode;

class EvidenceComparisonTest {
    final ObjectMapper json = new ObjectMapper();
    final Map<String,Object> first = new HashMap<>(), second = new HashMap<>();

    ObjectNode snapshot(int id, int offset, int seconds, Map<String,Object> binding) {
        var start = Instant.parse("2026-01-01T00:00:00Z").plusSeconds(offset);
        var end = start.plusSeconds(seconds);
        binding.put("windowStart", start.plusNanos(345000).atOffset(ZoneOffset.UTC));
        binding.put("windowEnd", end.plusNanos(345000).atOffset(ZoneOffset.UTC));
        binding.put("serviceLabel", "orders");
        binding.put("sourceId", "profile");
        binding.put("environment", "local");
        var r = json.createObjectNode().put("snapshotId","snap-"+id).put("taskId",""+id)
            .put("service","orders").put("environment","local").put("sourceId","profile").put("sourceFingerprint","source-a")
            .put("windowStart",start.toString()).put("windowEnd",end.toString())
            .put("sampledAt",end.toString()).put("completeness","complete");
        for (String field : new String[]{"requestedRange","effectiveRange"})
            r.putObject(field).put("start",start.toString()).put("end",end.toString());
        var views = r.putObject("observations");
        for (String kind : new String[]{"metrics","logs"}) {
            var view = views.putObject(kind).put("source",kind.equals("metrics") ? "prometheus" : "loki")
                .put("status","ok").put("completeness","complete").put("query",kind)
                .put("windowStart",start.toString()).put("windowEnd",end.toString())
                .put("windowPending",false).put("truncated",false);
            var samples = view.putArray("samples");
            if (kind.equals("logs")) samples.addObject().put("event",id == 1 ? "request_failed" : "health_ok");
            else {
                view.putArray("missingSignals");
                samples.addObject().put("signal","requests").put("value",3);
                samples.addObject().put("signal","min_up").put("value",1);
                samples.addObject().put("signal","errors").put("value",id == 1 ? 2 : 0);
                samples.addObject().put("signal","mean_seconds").put("value",id == 1 ? 0.4 : 0.1);
            }
        }
        return r;
    }

    final ObjectNode left = snapshot(1,0,60,first);
    ObjectNode right = snapshot(2,60,60,second);

    EvidenceComparison compare() {
        return EvidenceComparison.compare(Map.of("id",1,"result",left), Map.of("id",2,"result",right),first,second);
    }

    void rejected() {
        var result = compare();
        assertFalse(result.comparable());
        assertFalse(result.reasons().isEmpty());
        assertTrue(result.deltas().isEmpty());
    }

    @Test void touchingWindowsUseMillisecondsAndRetainFractionalMeasurements() {
        var result = compare();
        assertTrue(result.comparable(),result.reasons().toString());
        assertEquals(new BigDecimal("-0.3"),result.deltas().get("mean_seconds"));
        assertEquals(new BigDecimal("-2"),result.deltas().get("errors"));
    }

    @Test void neverCompareOverlappingReversedUnequalOrPendingWindows() {
        right = snapshot(2,59,60,second);
        rejected();
        right = snapshot(2,-60,60,second);
        rejected();
        right = snapshot(2,61,59,second);
        rejected();
        right = snapshot(2,60,60,second).put("sampledAt","2026-01-01T00:01:59Z");
        rejected();
        right = snapshot(2,60,60,second);
        ((ObjectNode)right.get("requestedRange")).put("end","2026-01-01T00:04:00Z");
        rejected();
        right.putNull("effectiveRange");
        rejected();
    }

    @Test void rejectChangedBindingsQueriesOrUnexpectedSource() {
        right.put("snapshotId","snap-1");
        rejected();
        right.put("snapshotId","snap-2");
        right.remove("sourceFingerprint");
        rejected();
        right.put("sourceFingerprint","source-b");
        rejected();
        right.put("sourceFingerprint","source-a");
        for (String[] pair : new String[][]{{"service","serviceLabel"},{"team","teamLabel"},
                {"sourceId","sourceId"},{"environment","environment"}}) {
            var original = second.get(pair[1]);
            right.put(pair[0],"other");
            rejected();
            second.put(pair[1],"other");
            rejected();
            second.put(pair[1],original);
            right = snapshot(2,60,60,second);
        }
        ((ObjectNode)right.at("/observations/metrics")).put("query","different");
        rejected();
        right = snapshot(2,60,60,second);
        second.put("sourceId","checkout-demo");
        right.put("sourceId","checkout-demo");
        rejected();
    }

    @Test void compareOnlyCompleteTracesFromTheSameScopeWhenEnabled() {
        for (var snapshot : new ObjectNode[]{left,right}) {
            var views = (ObjectNode)snapshot.get("observations");
            var trace = ((ObjectNode)views.get("logs")).deepCopy().put("source","skywalking").put("query","trace");
            trace.putArray("samples").addObject().put("kind","SERVER").put("event","span_error");
            views.set("traces",trace);
        }
        assertTrue(compare().comparable());
        var trace = (ObjectNode)right.at("/observations/traces");
        trace.put("truncated",true);
        rejected();
        trace.put("truncated",false).put("query","different");
        rejected();
        trace.put("query","trace").putArray("samples");
        rejected();
        ((ObjectNode)right.get("observations")).remove("traces");
        rejected();
    }

    @Test void incompleteOrEmptyEvidenceDoesNotProduceDeltas() {
        for (String view : new String[]{"logs","metrics"}) {
            for (String status : new String[]{"empty","pending","error"}) {
                right = snapshot(2,60,60,second);
                ((ObjectNode)right.at("/observations/"+view)).put("status",status);
                rejected();
            }
            right = snapshot(2,60,60,second);
            ((ObjectNode)right.at("/observations/"+view)).put("truncated",true);
            rejected();
            right = snapshot(2,60,60,second);
            ((ObjectNode)right.at("/observations/"+view)).putArray("samples");
            rejected();
        }
        right = snapshot(2,60,60,second);
        ((ObjectNode)right.at("/observations/metrics/samples/0")).put("value",0);
        rejected();
        right = snapshot(2,60,60,second);
        ((ObjectNode)right.at("/observations/metrics/samples/2")).put("signal","requests");
        rejected();
    }
}
