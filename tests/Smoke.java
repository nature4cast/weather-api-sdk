import com.nature4cast.weather.WeatherClient;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.*;

class Smoke {
    public static void main(String[] args) throws Exception {
        String[] urls = System.getenv("WEATHER_API_URLS").split(",");
        for (String url : urls)
            if (!url.startsWith("http://127.0.0.1:")) throw new IllegalArgumentException();
        String past = LocalDate.now(ZoneOffset.UTC).minusDays(12)
                .format(DateTimeFormatter.BASIC_ISO_DATE) + "00";
        for (int i = 0; i < 3; i++) {
            var client = i == 1
                    ? new WeatherClient(System.getenv("WEATHER_API_KEY"),
                            "http://127.0.0.1:1", urls[1], urls[2])
                    : new WeatherClient();
            var result = client.query(Map.of("sources", List.of("hres"),
                    "cycle", i == 2 ? past : "latest", "longitude", 102.71, "latitude", 25.04,
                    "variables", List.of("u100"), "lead_end", 2, "missing", "strict"));
            if (!result.node().toString().equals(urls[i]) ||
                    result.body().at("/results/hres/forecasts/0/values/u100").isEmpty())
                throw new AssertionError();
            System.out.println(i + " OK");
        }
    }
}
