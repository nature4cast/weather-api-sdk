package com.nature4cast.weather;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;

import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.*;

public final class WeatherClient {
    private static final String DEFAULT_URLS = String.join(",",
            "https://weather.nature4cast.com",
            "https://weather1.nature4cast.com",
            "https://weather2.nature4cast.com:12443");
    private static final DateTimeFormatter CYCLE = DateTimeFormatter.ofPattern("uuuuMMddHH")
            .withResolverStyle(java.time.format.ResolverStyle.STRICT);
    private static final Set<Integer> RETRY = Set.of(404, 409, 502, 503, 504);
    private static final ObjectMapper JSON = new ObjectMapper();
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(3)).build();
    private final List<URI> nodes;
    private final String key;

    public WeatherClient() {
        this(System.getenv("WEATHER_API_KEY"));
    }

    public WeatherClient(String key) {
        this(key, configuredUrls());
    }

    private static String[] configuredUrls() {
        String[] urls = System.getenv().getOrDefault("WEATHER_API_URLS", DEFAULT_URLS).split(",", -1);
        if (urls.length != 3) throw new IllegalArgumentException("WEATHER_API_URLS 需要三个地址");
        return urls;
    }

    public List<URI> nodes() {
        return nodes;
    }

    public WeatherClient(String key, String... urls) {
        if (key == null || key.isBlank() || (urls.length != 1 && urls.length != 3))
            throw new IllegalArgumentException("需要 API Key 和一个或三个地址");
        this.key = key;
        nodes = Arrays.stream(urls).map(String::strip).map(URI::create).toList();
        for (URI uri : nodes) {
            boolean local = "http".equals(uri.getScheme()) && uri.getHost() != null
                    && Set.of("localhost", "127.0.0.1", "[::1]").contains(uri.getHost());
            if (uri.getHost() == null || uri.getUserInfo() != null || uri.getQuery() != null
                    || uri.getFragment() != null || (!local && !"https".equals(uri.getScheme())))
                throw new IllegalArgumentException("请使用可信 HTTPS 地址或本机回环地址");
        }
    }

    public static final class ApiException extends IOException {
        public final int status;
        public final String requestId;
        ApiException(int status, String id, String body) {
            super("HTTP " + status + " " + body);
            this.status = status;
            this.requestId = id;
        }
    }

    public record Plan(URI node, JsonNode estimate) {}
    public record Result(URI node, String requestId, String idempotencyKey, JsonNode body) {}

    private Result call(URI node, String path, JsonNode data, String token)
            throws IOException, InterruptedException {
        var request = HttpRequest.newBuilder(node.resolve(path)).timeout(Duration.ofSeconds(120))
                .header("X-API-Key", key);
        if (data != null) request.header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofByteArray(JSON.writeValueAsBytes(data)));
        if (token != null) request.header("Idempotency-Key", token);
        var response = http.send(request.build(), HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        String id = response.headers().firstValue("X-Request-Id").orElse(null);
        if (response.statusCode() != 200)
            throw new ApiException(response.statusCode(), id, response.body());
        return new Result(node, id, token, JSON.readTree(response.body()));
    }

    private static boolean historical(JsonNode q, Instant now) {
        var times = new ArrayList<String>();
        if (q.hasNonNull("start")) {
            int hour = 0;
            if (q.hasNonNull("hours")) {
                hour = 24;
                for (var h : q.get("hours")) hour = Math.min(hour, h.asInt());
            }
            times.add(q.get("start").asText() + String.format(Locale.ROOT, "%02d", hour));
        } else if (q.hasNonNull("cycles")) {
            for (var c : q.get("cycles")) times.add(c.asText());
        } else {
            String cycle = q.path("cycle").asText("latest");
            if (Set.of("latest", "latest_each", "latest_common").contains(cycle)) return false;
            times.add(cycle);
        }
        Instant cutoff = now.minus(Duration.ofHours(168));
        return times.stream().map(c -> LocalDateTime.parse(c, CYCLE))
                .anyMatch(t -> t.toInstant(ZoneOffset.UTC).isBefore(cutoff));
    }

    public Plan estimate(Map<String, ?> params) throws IOException, InterruptedException {
        ObjectNode q = JSON.valueToTree(params);
        int start = historical(q, Instant.now()) ? nodes.size() - 1 : 0;
        for (int i = start; ; i++) {
            URI node = nodes.get(i);
            try {
                return new Plan(node, call(node, "/v2/estimate", q, null).body());
            } catch (IOException e) {
                if (i == nodes.size() - 1 || (e instanceof ApiException a && !RETRY.contains(a.status)))
                    throw e;
            }
        }
    }

    public Result query(Map<String, ?> params) throws IOException, InterruptedException {
        Plan plan = estimate(params);
        if (!plan.estimate().path("allowed").asBoolean()) throw new IOException("当前节点额度不足");
        return call(plan.node(), "/v2/query", JSON.valueToTree(params), UUID.randomUUID().toString());
    }

    public JsonNode sources() throws IOException, InterruptedException {
        return call(nodes.get(0), "/v2/sources", null, null).body().get("sources");
    }

    public JsonNode cycles(String source) throws IOException, InterruptedException {
        return call(nodes.get(nodes.size() - 1), "/v2/cycles?source=" +
                URLEncoder.encode(source, StandardCharsets.UTF_8), null, null).body().get("cycles");
    }

    public JsonNode usage() throws IOException, InterruptedException {
        return call(nodes.get(0), "/usage", null, null).body();
    }
}
