import 'dart:convert';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'config.dart';

class Api {
  static Future<String?> token() async =>
      (await SharedPreferences.getInstance()).getString("token");

  static Future<void> setToken(String t) async =>
      (await SharedPreferences.getInstance()).setString("token", t);

  static Future<void> clearToken() async =>
      (await SharedPreferences.getInstance()).remove("token");

  static Future<Map<String,String>> headers() async {
    final t=await token();
    return {"Content-Type":"application/json",if(t!=null)"Authorization":"Bearer $t"};
  }

  static Future<dynamic> get(String path) async {
    final r=await http.get(Uri.parse("$apiBaseUrl$path"),headers:await headers());
    if(r.statusCode>=400) throw Exception(r.body);
    return jsonDecode(r.body);
  }

  static Future<dynamic> post(String path,Map<String,dynamic> body) async {
    final r=await http.post(Uri.parse("$apiBaseUrl$path"),
      headers:await headers(),body:jsonEncode(body));
    if(r.statusCode>=400) throw Exception(r.body);
    return jsonDecode(r.body);
  }

  static Future<dynamic> delete(String path) async {
    final r=await http.delete(Uri.parse("$apiBaseUrl$path"),headers:await headers());
    if(r.statusCode>=400) throw Exception(r.body);
    return jsonDecode(r.body);
  }
}
