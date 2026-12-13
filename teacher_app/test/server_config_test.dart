import 'package:flutter_test/flutter_test.dart';
import 'package:teacher_app/services/server_config.dart';

void main() {
  group('ServerConfig.normalize', () {
    test('https link ko saaf karta hai', () {
      expect(ServerConfig.normalize('https://test.example.com'), 'https://test.example.com');
      expect(ServerConfig.normalize('https://test.example.com/'), 'https://test.example.com');
      expect(ServerConfig.normalize('  https://test.example.com/login/?x=1 '), 'https://test.example.com');
    });

    test('scheme na ho to https lagata hai', () {
      expect(ServerConfig.normalize('test.example.com'), 'https://test.example.com');
    });

    test('port rakhta hai', () {
      expect(ServerConfig.normalize('https://test.example.com:8443/'), 'https://test.example.com:8443');
    });

    test('ghalat link radd', () {
      expect(ServerConfig.normalize(''), isNull);
      expect(ServerConfig.normalize('   '), isNull);
      expect(ServerConfig.normalize('http://test.example.com'), isNull);
      expect(ServerConfig.normalize('test example.com'), isNull);
      expect(ServerConfig.normalize('abc'), isNull);
    });
  });
}
