import com.nature4cast.weather.WeatherClient;
import java.util.List;

class Addresses {
    public static void main(String[] args) {
        var expected = List.of("https://weather.nature4cast.com",
                "https://weather1.nature4cast.com", "https://weather2.nature4cast.com:12443");
        var explicit = new WeatherClient("test", expected.toArray(String[]::new));
        if (!explicit.nodes().stream().map(Object::toString).toList().equals(expected))
            throw new AssertionError();
        try {
            var client = new WeatherClient("test");
            if (args.length != 0 || !client.nodes().equals(explicit.nodes()))
                throw new AssertionError();
        } catch (IllegalArgumentException e) {
            if (args.length == 0) throw e;
        }
    }
}
