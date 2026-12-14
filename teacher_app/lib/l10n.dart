/// Zaban: 'ur' = Roman Urdu (default), 'en' = English.
/// tr('Roman Urdu text') English mein badalta hai (neeche ki lughat se), tr('Roman', 'English') seedha dono deta hai.
/// Jo text lughat mein nahi, wo Roman Urdu hi dikhta hai. Server ke apne jawabi messages Roman Urdu mein aate hain.
class Lang {
  static String code = 'en';
  static bool get isEn => code == 'en';
}

String tr(String ur, [String? en]) {
  if (!Lang.isEn) return ur;
  return en ?? _en[ur] ?? ur;
}

const Map<String, String> _en = {
  'Yeh hissa nahi khul saka. Peeche ja kar dobara koshish karein.': 'This part could not open. Go back and try again.',
  // tabs
  'Home': 'Home',
  'Books': 'Books',
  'Sawal': 'Questions',
  'Papers': 'Papers',
  'Account': 'Account',
  // common
  'Nahi': 'No',
  'Rehne dein': 'Cancel',
  'Save': 'Save',
  'Dobara koshish': 'Try again',
  'Kuch masla aa gaya': 'Something went wrong',
  'Net nahi hai. Purana data dikha rahe hain.': 'You are offline. Showing saved data.',
  'Kuch ghalat ho gaya. Dobara koshish karein.': 'Something went wrong. Please try again.',
  'Internet nahi chal raha. Net check karein aur dobara koshish karein.': 'No internet. Check your connection and try again.',
  'Server ne der laga di. Net check karein aur dobara koshish karein.': 'The server took too long. Check your connection and try again.',
  'Dobara login karein.': 'Please log in again.',
  'Username ya password galat hai.': 'Wrong username or password.',
  'Aap ka account band hai, school admin se rabta karein.': 'Your account is disabled. Please contact your school admin.',
  'Yeh kaam sirf school admin kar sakta hai.': 'Only the school admin can do this.',
  'Aap ka session khatam ho gaya, dobara login karein.': 'Your session has ended. Please log in again.',
  'Server mein masla aa gaya. Thori dair baad dobara koshish karein.': 'Server problem. Please try again in a little while.',
  // account
  'School admin': 'School admin',
  'Teacher': 'Teacher',
  'School': 'School',
  'Teachers': 'Teachers',
  'Password badlein': 'Change password',
  'Privacy policy': 'Privacy policy',
  'Account delete karein': 'Delete account',
  'Logout': 'Logout',
  'Kya aap logout karna chahte hain?': 'Do you want to log out?',
  'Haan, logout': 'Yes, log out',
  'Apna naam': 'Your name',
  'Naam': 'Name',
  'Naam badlein': 'Edit name',
  'Naam save ho gaya.': 'Name saved.',
  'School admin ne aap ko aarzi password diya hai. Apna password abhi badal lein.':
      'Your school admin gave you a temporary password. Please change it now.',
  // home
  'Shortcuts': 'Shortcuts',
  'Chal rahe jobs': 'Running requests',
  'Haali papers': 'Recent papers',
  'Approved sawal': 'Approved questions',
  'Review baqi': 'Pending review',
  'Aaj ki jobs baqi': 'Requests left today',
  'Kitab upload': 'Upload book',
  'Books dekhein': 'View books',
  'Abhi koi job nahi chal rahi.': 'No request is running right now.',
  // login
  'Apne school account se login karein': 'Log in with your school account',
  'Login': 'Login',
  'Naya school account banayein': 'Create a new school account',
};
